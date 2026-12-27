// SPDX-License-Identifier: GPL-2.0-only
#include <linux/moduleparam.h>
#include <linux/preempt.h>
#include <asm/cpufeature.h>
#include <asm/simd.h>
#include "zstd_match_simd.h"

bool zstd_match_simd = true;
module_param_named(match_simd, zstd_match_simd, bool, 0644);
MODULE_PARM_DESC(match_simd, "Enable bounded x86 vector matching for long Zstd matches");

size_t zstd_match_x86(const u8 *a, const u8 *b, size_t n)
{
	const u64 base = XFEATURE_MASK_SSE | XFEATURE_MASK_YMM;
	size_t count;
	bool wide;

	if (!READ_ONCE(zstd_match_simd) || !n || n > 4096 || (n & 63) ||
	    !in_task() || !may_use_simd())
		return (size_t)-1;

	wide = cpu_feature_enabled(X86_FEATURE_AVX512F) &&
	       cpu_feature_enabled(X86_FEATURE_AVX512BW) &&
	       cpu_has_xfeatures(base | XFEATURE_MASK_AVX512, NULL);
	if (!wide && !(cpu_feature_enabled(X86_FEATURE_AVX2) &&
		       cpu_has_xfeatures(base, NULL)))
		return (size_t)-1;

	/* No allocations, scheduling, or unbounded scans in the FPU section. */
	kernel_fpu_begin();
	if (wide)
		count = zstd_match_avx512(a, b, n);
	else
		count = zstd_match_avx2(a, b, n);
	kernel_fpu_end();
	return count;
}
