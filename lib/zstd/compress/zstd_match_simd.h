/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef ZSTD_MATCH_SIMD_H
#define ZSTD_MATCH_SIMD_H

#ifdef CONFIG_ZSTD_X86_SIMD
extern bool zstd_match_simd;
size_t zstd_match_avx2(const u8 *a, const u8 *b, size_t n);
size_t zstd_match_avx512(const u8 *a, const u8 *b, size_t n);

/* SIZE_MAX means the caller must finish with the portable matcher. */
size_t zstd_match_x86(const u8 *a, const u8 *b, size_t n);

#ifdef ZSTD_COMPRESS_H
/* Keep all FPU handling and tail checks out of the normal inner loop. */
static noinline __cold size_t
ZSTD_countLong(const u8 *a, const u8 *b, const u8 *end)
{
	const size_t len = (size_t)(end - a);
	size_t prefix = ZSTD_count(a, b, a + 512);
	size_t vector, n;

	if (prefix != 512)
		return prefix;

	n = (len - prefix) & ~(size_t)63;
	/* Bound each kernel FPU section independently of block size. */
	while (n) {
		size_t chunk = n > 4096 ? 4096 : n;

		vector = zstd_match_x86(a + prefix, b + prefix, chunk);
		if (vector == (size_t)-1)
			break;
		if (vector != chunk)
			return prefix + vector;
		prefix += chunk;
		n -= chunk;
	}
	if (prefix == len)
		return prefix;
	return prefix + ZSTD_count(a + prefix, b + prefix, end);
}

/* Only for the single-segment, no-dictionary fast/dfast loops. */
FORCE_INLINE_TEMPLATE size_t ZSTD_countFast(const u8 *a, const u8 *b, const u8 *end)
{
	const size_t len = (size_t)(end - a);

	/* The first word normally differs. Avoid extra work on that path. */
	if (LIKELY(len >= sizeof(size_t))) {
		const size_t diff = MEM_readST(a) ^ MEM_readST(b);

		if (diff)
			return ZSTD_NbCommonBytes(diff);

		/* A probe can rule out long runs but never proves equality. */
		if (UNLIKELY(len >= 1536 && len <= 131072 &&
			     MEM_readST(a + 1024) == MEM_readST(b + 1024)))
			return ZSTD_countLong(a, b, end);
		return sizeof(size_t) + ZSTD_count(a + sizeof(size_t), b + sizeof(size_t), end);
	}
	return ZSTD_count(a, b, end);
}
#endif
#else
#define ZSTD_countFast ZSTD_count
#endif
/* use_simd is a template constant. The scalar loop has no per-match gate. */
#define ZSTD_countSelected(a, b, end, use_simd) \
	((use_simd) ? ZSTD_countFast((a), (b), (end)) : ZSTD_count((a), (b), (end)))
#endif
