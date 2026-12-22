from pathlib import Path
import subprocess as sp
for src,name in [('ubuntu-sdw.c','before'),('module/intel-sdw-acpi.c','after')]:
 s=Path(src).read_text()
 code=r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdint.h>
typedef uint32_t u32;
#define SDW_INTEL_MAX_LINKS 5
#define GENMASK(h,l) (~0UL >> (63UL - (h)))
#define hweight32 __builtin_popcount
#define dev_err(...) ((void)0)
#define dev_warn(...) ((void)0)
#define fwnode_property_read_u32(node,key,out) (out == &tmp ? (legacy ? -1 : (tmp=input,0)) : (count=input,0))
static long scan(int legacy,u32 input){
''' + s[s.index('unsigned long list'):s.index('if (!adev)')]+s[s.index('ret = fwnode_property_read_u32(fwnode'):s.index('dev_dbg(&adev->dev, "ACPI reports')]+r'''
return list;
}
int main(void){
for(unsigned i=0;i<130;i++) assert(scan(1,i)==((i&&i<=5)?(1L<<i)-1:-EINVAL));
assert(scan(1,UINT32_MAX)==-EINVAL);
for(unsigned i=0;i<32;i++) assert(scan(0,i)==(i?(long)i:-EINVAL));
assert(scan(0,63)==-EINVAL);
puts("164 cases PASS");
}'''
 Path(name+'.c').write_text(code)
 sp.run(['gcc','-O1','-fsanitize=undefined','-fno-sanitize-recover=all',name+'.c','-o',name],check=True)
 r=sp.run(['./'+name],capture_output=True,text=True)
 print(name,r.returncode,r.stderr,r.stdout)
 assert ('shift exponent' in r.stderr if name=='before' else r.returncode==0)
