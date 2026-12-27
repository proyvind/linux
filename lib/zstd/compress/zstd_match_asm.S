/* SPDX-License-Identifier: GPL-2.0-only */
#include <linux/linkage.h>

/*
 * First mismatch in two possibly overlapping byte strings. Caller owns
 * the FPU and passes a positive multiple of 64, no larger than 4096.
 * Never access the scalar tail. No ABI state is live in vector registers.
 */
SYM_FUNC_START(zstd_match_avx512)
	xorl	%eax, %eax
.Lmore512:
	vmovdqu8 (%rdi,%rax), %zmm0
	vpcmpneqb (%rsi,%rax), %zmm0, %k1
	kmovq	%k1, %rcx
	testq	%rcx, %rcx
	jnz	.Lfound512
	addq	$64, %rax
	cmpq	%rdx, %rax
	jb	.Lmore512
	jmp	.Ldone512
.Lfound512:
	/* Non-zero input, so legacy BSF decoding is equivalent. */
	tzcntq	%rcx, %rcx
	addq	%rcx, %rax
.Ldone512:
	vzeroupper
	RET
SYM_FUNC_END(zstd_match_avx512)

SYM_FUNC_START(zstd_match_avx2)
	xorl	%eax, %eax
.Lmore256:
	vmovdqu	(%rdi,%rax), %ymm0
	vpcmpeqb (%rsi,%rax), %ymm0, %ymm1
	vpmovmskb %ymm1, %ecx
	xorl	$-1, %ecx
	jnz	.Lfound256
	addq	$32, %rax
	cmpq	%rdx, %rax
	jb	.Lmore256
	jmp	.Ldone256
.Lfound256:
	tzcntl	%ecx, %ecx
	addq	%rcx, %rax
.Ldone256:
	vzeroupper
	RET
SYM_FUNC_END(zstd_match_avx2)
