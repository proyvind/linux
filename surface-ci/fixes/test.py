from pathlib import Path
import subprocess
s=Path("surface_battery.c").read_text().split("static int spwr_battery_get_property(")[1]
s=s[s.index("u32 seq"):s.index("/* Abort if battery")]
d=Path("dptf_power.c").read_text()
d=d[d.index("if (event == 0x82"):d.index('dev_err(&pdev->dev, "Unsupported event')]
p=Path("pci/pcie/portdrv.c").read_text()
p=p[p.index("if (pci_find_ext_capability(dev, PCI_EXT_CAP_ID_DPC) &&"):p.index("/* Enable bandwidth control")]
code="""
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <errno.h>
#include <stdio.h>
typedef uint32_t u32;
struct state { u32 timeout_seq; unsigned long timestamp; };
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,y) ((x)=(y))
#define mutex_lock(x) (bat->timeout_seq+=intervening)
#define spwr_battery_update_bst_unlocked(a,b) (calls++,rc)
int calls;
int read_bat(struct state *bat,int intervening,int rc){
"""+s+"""
out: return status;}
#define dmi_match(k,str) (mask & k)
#define DMI_SYS_VENDOR 1
#define DMI_PRODUCT_SKU 2
#define acpi_dev_hid_uid_match(a,b,c) (mask & 4)
#define dev_dbg(...) ((void)0)
int notify(int event,int mask){
"""+d.replace("return;","return 1;")+"""return 0;}
#define pci_find_ext_capability(a,b) (mask&1)
#define pci_aer_available() (mask&2)
#define pcie_ports_dpc_native (mask&4)
#define pcie_aer_is_native(a) ((mask&8)&&(mask&16))
#define PCIE_PORT_SERVICE_DPC 1
int checkport(int mask){int services=0;
"""+p+"""return services;}
int main(void){
 for(int i=0;i<32;i++)assert(checkport(i)==((i&3)==3&&((i&4)||(i&24)==24)));
 for(int i=0;i<8;i++)for(int e=0;e<256;e++)assert(notify(e,i)==(e==130&&i==7));
 int codes[]={0,-ETIMEDOUT,-EREMOTEIO,-EINVAL};
 for(int i=0;i<64;i++){
 struct state b={i&1?UINT32_MAX:3,(i>>1)&1};
 u32 prev=b.timeout_seq, delta=(i>>2)&3;
 int rc=codes[i>>4],skip=delta&&!b.timestamp;
 calls=0;assert(read_bat(&b,delta,rc)==(skip?-ETIMEDOUT:rc));
 assert(calls==!skip);assert(b.timeout_seq==prev+delta+(!skip&&rc==-ETIMEDOUT));}
 puts("PASS 32 PCI, 2048 DPTF, 64 battery");}
"""
Path("test.c").write_text(code)
subprocess.run(["gcc","-O2","-fsanitize=undefined","-fno-sanitize-recover","test.c","-o","test"],check=True)
subprocess.run(["./test"],check=True)
