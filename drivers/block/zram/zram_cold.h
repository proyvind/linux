/* SPDX-License-Identifier: GPL-2.0-only */
/* Internal to zram_drv.c. All grouping is opt-in, per device. */
#include <linux/refcount.h>
#include <linux/workqueue.h>
#include <linux/zstd.h>

#define COLD_MAX 16
#define COLD_BYTES (COLD_MAX * PAGE_SIZE)

/* Immutable after publication, except for the per-slot references. */
struct cold_group {
	unsigned long first;
	unsigned long handle;
	refcount_t refs;
	u16 bytes;
	u16 pages;
};

struct zram_cold {
	struct delayed_work work;
	struct zram *zram;
	unsigned long cursor;
	u32 seconds;
	atomic64_t groups, members, reads;

	/* Readers take slot lock then decode_lock. No allocations on read. */
	struct mutex decode_lock;
	zstd_dctx *decoder;
	void *dmem;
	u8 *input, *decoded;

	/* Private to the worker. */
	zstd_cctx *encoder;
	zstd_parameters params;
	void *cmem;
	struct page *page;
	u8 *raw, *out;
};

static void cold_put(struct zram *zram, unsigned long handle)
{
	struct cold_group *g = (void *)handle;

	atomic64_dec(&zram->cold->members);
	if (!refcount_dec_and_test(&g->refs))
		return;
	zs_free(zram->mem_pool, g->handle);
	atomic64_sub(g->bytes, &zram->stats.compr_data_size);
	atomic64_dec(&zram->cold->groups);
	kfree(g);
}

static int cold_read(struct zram *zram, struct page *page, unsigned long index)
{
	struct cold_group *g = (void *)get_slot_handle(zram, index);
	struct zram_cold *c = zram->cold;
	size_t want = g->pages * PAGE_SIZE;
	struct scatterlist sg[2];
	size_t n;

	if (index - g->first >= g->pages || want > COLD_BYTES ||
	    !g->bytes || g->bytes > PAGE_SIZE)
		return -EIO;

	guard(mutex)(&c->decode_lock);
	zs_obj_read_sg_begin(zram->mem_pool, g->handle, sg, g->bytes);
	n = sg_copy_to_buffer(sg, sg_nents(sg), c->input, g->bytes);
	zs_obj_read_sg_end(zram->mem_pool, g->handle);
	if (n != g->bytes ||
	    zstd_decompress_dctx(c->decoder, c->decoded, want, c->input, n) != want)
		return -EIO;
	memcpy_to_page(page, 0, c->decoded + (index - g->first) * PAGE_SIZE, PAGE_SIZE);
	atomic64_inc(&c->reads);
	return 0;
}

/*
 * dev_lock excludes all other post-processors. Slot access, replacement
 * and discard invalidate PP_SLOT, even if an allocator recycles a handle.
 * Acquire the complete set with non-blocking tries in increasing order.
 * No memory allocation, compression or waiting while holding multiple slots.
 */
static bool cold_publish(struct zram_cold *c, struct cold_group *g,
			 unsigned long *old, unsigned int before)
{
	struct zram *zram = c->zram;
	unsigned long index, first = g->first;
	unsigned int i, locked = 0, count = g->pages;
	bool ok = false;

	for (i = 0; i < count; i++) {
		index = first + i;
		if (!slot_trylock(zram, index))
			goto out;
		locked++;
		if (!test_slot_flag(zram, index, ZRAM_PP_SLOT) ||
		    get_slot_handle(zram, index) != old[i])
			goto out;
	}

	refcount_set(&g->refs, count);
	for (i = 0; i < count; i++) {
		index = first + i;
		clear_slot_flag(zram, index, ZRAM_PP_SLOT);
		set_slot_handle(zram, index, (unsigned long)g);
		set_slot_size(zram, index, DIV_ROUND_UP(g->bytes, count));
		set_slot_flag(zram, index, ZRAM_COLD);
	}
	atomic64_sub(before - g->bytes, &zram->stats.compr_data_size);
	atomic64_inc(&c->groups);
	atomic64_add(count, &c->members);
	ok = true;
out:
	while (locked)
		slot_unlock(zram, first + --locked);
	/* Once unlocked the final slot may drop the last group reference. */
	if (ok)
		for (i = 0; i < count; i++)
			zs_free(zram->mem_pool, old[i]);
	return ok;
}

static bool cold_pack(struct zram_cold *c, unsigned long first, unsigned int count,
		      unsigned long *old, unsigned int before)
{
	struct zram *zram = c->zram;
	struct cold_group *g;
	unsigned long handle;
	size_t n;

	n = zstd_compress_cctx(c->encoder, c->out, PAGE_SIZE, c->raw,
			       count * PAGE_SIZE, &c->params);
	if (!n || zstd_is_error(n) || n > PAGE_SIZE)
		return false;

	g = kmalloc(sizeof(*g), GFP_NOWAIT | __GFP_NOWARN);
	if (!g)
		return false;
	/* Allow room for object rounding and require at least 12.5% savings. */
	if (n + ksize(g) + 128 > before - before / 8)
		goto fail;
	handle = zs_malloc(zram->mem_pool, n, GFP_NOWAIT | __GFP_NOWARN |
			   __GFP_HIGHMEM | __GFP_MOVABLE, NUMA_NO_NODE);
	if (IS_ERR_VALUE(handle))
		goto fail;
	if (zram_can_store_page(zram)) {
		zs_obj_write(zram->mem_pool, handle, c->out, n);
		g->first = first;
		g->pages = count;
		g->bytes = n;
		g->handle = handle;
		if (cold_publish(c, g, old, before))
			return true;
	}
	zs_free(zram->mem_pool, handle);
fail:
	kfree(g);
	return false;
}

/*
 * Snapshot under one slot lock at a time. An older run qualifies for a
 * larger frame. An incomplete or oversized frame falls back to a shorter
 * prefix, leaving the remaining pages eligible for the next scan.
 */
static unsigned int cold_scan(struct zram_cold *c, unsigned long first,
			      unsigned long remaining, u32 now, unsigned int *budget)
{
	struct zram *zram = c->zram;
	unsigned long old[COLD_MAX], index;
	unsigned int sum[COLD_MAX], nr = 0, count, step;
	u32 age = U32_MAX;

	while (nr < COLD_MAX && nr < remaining && *budget) {
		struct zram_table_entry *entry = &zram->table[first + nr];

		index = first + nr;
		if (!slot_trylock(zram, index))
			break;
		/* A concurrent access can have a later timestamp than now. */
		if (!entry->attr.ac_time || entry->attr.ac_time > now) {
			slot_unlock(zram, index);
			break;
		}
		age = min(age, now - entry->attr.ac_time);
		if (!get_slot_handle(zram, index) ||
		    test_slot_flag(zram, index, ZRAM_COLD) ||
		    test_slot_flag(zram, index, ZRAM_SAME) ||
		    test_slot_flag(zram, index, ZRAM_HUGE) ||
		    test_slot_flag(zram, index, ZRAM_WB) ||
		    test_slot_flag(zram, index, ZRAM_PP_SLOT) ||
		    get_slot_comp_priority(zram, index) ||
		    age < c->seconds * (nr / 4 + 1)) {
			slot_unlock(zram, index);
			break;
		}

		(*budget)--;
		if (read_from_zspool(zram, c->page, index)) {
			slot_unlock(zram, index);
			break;
		}
		old[nr] = get_slot_handle(zram, index);
		sum[nr] = (nr ? sum[nr - 1] : 0) + get_slot_size(zram, index);
		set_slot_flag(zram, index, ZRAM_PP_SLOT);
		slot_unlock(zram, index);
		memcpy_from_page(c->raw + nr * PAGE_SIZE, c->page, 0, PAGE_SIZE);
		nr++;
	}

	for (count = COLD_MAX; count >= 4; count /= 2) {
		if (nr >= count && cold_pack(c, first, count, old, sum[count - 1]))
			break;
	}
	if (count < 4)
		count = 0;
	/* Avoid retrying the same failed prefix on every adjacent slot. */
	step = count ? count : (nr >= 4 ? 4 : 1);
	while (nr > count) {
		index = first + --nr;
		slot_lock(zram, index);
		clear_slot_flag(zram, index, ZRAM_PP_SLOT);
		slot_unlock(zram, index);
	}
	return step;
}

static void cold_work(struct work_struct *work)
{
	struct zram_cold *c = container_of(to_delayed_work(work),
					    struct zram_cold, work);
	struct zram *zram = c->zram;
	unsigned long end;
	unsigned int budget = 128;

	/* Reset cancels this work synchronously under dev_lock. Never wait
	 * for that lock here, even on the requeue path.
	 */
	if (down_write_trylock(&zram->dev_lock)) {
		end = zram->disksize >> PAGE_SHIFT;
		if (c->cursor >= end)
			c->cursor = 0;
		end = min(end, c->cursor + 4096);
		while (budget && c->cursor < end) {
			unsigned int step = cold_scan(c, c->cursor, end - c->cursor,
						      (u32)ktime_get_boottime_seconds(),
						      &budget);

			c->cursor += step;
			cond_resched();
		}
		up_write(&zram->dev_lock);
	}
	queue_delayed_work(system_freezable_power_efficient_wq, &c->work, HZ);
}

static void cold_destroy(struct zram_cold *c)
{
	if (!c)
		return;
	if (c->page)
		__free_page(c->page);
	vfree(c->cmem);
	vfree(c->dmem);
	vfree(c->raw);
	vfree(c->decoded);
	kfree(c);
}

static struct zram_cold *cold_create(struct zram *zram)
{
	struct zram_cold *c;
	size_t cs, ds;

	c = kzalloc(sizeof(*c), GFP_KERNEL);
	if (!c)
		return NULL;
	c->params = zstd_get_params(3, COLD_BYTES);
	cs = zstd_cctx_workspace_bound(&c->params.cParams);
	ds = zstd_dctx_workspace_bound();
	c->cmem = vzalloc(cs);
	c->dmem = vzalloc(ds);
	c->page = alloc_page(GFP_KERNEL);
	c->raw = vzalloc(COLD_BYTES + PAGE_SIZE);
	c->decoded = vzalloc(COLD_BYTES + PAGE_SIZE);
	if (!c->page || !c->cmem || !c->dmem || !c->raw || !c->decoded)
		goto fail;
	c->out = c->raw + COLD_BYTES;
	c->input = c->decoded + COLD_BYTES;
	c->encoder = zstd_init_cctx(c->cmem, cs);
	c->decoder = zstd_init_dctx(c->dmem, ds);
	if (!c->encoder || !c->decoder)
		goto fail;
	c->zram = zram;
	mutex_init(&c->decode_lock);
	INIT_DELAYED_WORK(&c->work, cold_work);
	return c;
fail:
	cold_destroy(c);
	return NULL;
}

static ssize_t cold_pack_seconds_show(struct device *dev,
				      struct device_attribute *attr, char *buf)
{
	struct zram *zram = dev_to_zram(dev);

	guard(rwsem_read)(&zram->dev_lock);
	return sysfs_emit(buf, "%u\n", zram->cold ? zram->cold->seconds : 0);
}

static ssize_t cold_pack_seconds_store(struct device *dev,
				       struct device_attribute *attr,
				       const char *buf, size_t len)
{
	struct zram *zram = dev_to_zram(dev);
	u32 seconds;

	if (kstrtou32(buf, 10, &seconds) || seconds > U32_MAX / 4)
		return -EINVAL;
	guard(rwsem_write)(&zram->dev_lock);
	if (!init_done(zram))
		return -EINVAL;
#ifdef CONFIG_ZRAM_WRITEBACK
	if (zram->backing_dev)
		return -EOPNOTSUPP;
#endif
	if (strcmp(zram->comp_algs[0], "zstd") || zram->params[0].dict_sz)
		return -EOPNOTSUPP;
	if (!zram->cold) {
		if (!seconds)
			return len;
		zram->cold = cold_create(zram);
		if (!zram->cold)
			return -ENOMEM;
	}
	cancel_delayed_work_sync(&zram->cold->work);
	zram->cold->seconds = seconds;
	if (seconds)
		queue_delayed_work(system_freezable_power_efficient_wq,
				   &zram->cold->work, HZ);
	return len;
}

static ssize_t cold_pack_stat_show(struct device *dev, struct device_attribute *attr,
				   char *buf)
{
	struct zram *zram = dev_to_zram(dev);
	struct zram_cold *c;

	guard(rwsem_read)(&zram->dev_lock);
	c = zram->cold;
	return sysfs_emit(buf, "%lld %lld %lld\n", c ? atomic64_read(&c->groups) : 0,
			  c ? atomic64_read(&c->members) : 0,
			  c ? atomic64_read(&c->reads) : 0);
}

static DEVICE_ATTR_RW(cold_pack_seconds);
static DEVICE_ATTR_RO(cold_pack_stat);
