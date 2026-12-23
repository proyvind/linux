"""Exercise RX BA lifetime paths with a stubbed allocator and firmware."""
from pathlib import Path
import subprocess
src = Path("drivers/net/wireless/intel/iwlwifi/mvm/sta.c").read_text()
start = src.index("int iwl_mvm_sta_rx_agg(")
func = src[start:src.index("\n}", start)+2]
code = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdlib.h>
#include <stdint.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint16_t u16;
struct iwl_mvm_baid_data {
 int baid, timeout, last_rx, tid, sta_mask, buf_size, entries_per_queue, session_timer;
 struct iwl_mvm *mvm;
 struct iwl_mvm_baid_data **rcu_ptr;
 char entries[][32];
};
struct trans { struct { int num_rxqs; } info; };
struct iwl_mvm { struct trans *trans; int rx_ba_sessions;
 struct iwl_mvm_baid_data *baid_map[8]; };
struct ieee80211_sta { int tid_to_baid[16]; };
#define iwl_mvm_sta ieee80211_sta
#define iwl_mvm_sta_from_mac80211(s) (s)
#define iwl_mvm_has_new_tx_api(m) true
#define iwl_mvm_has_new_rx_api(m) true
#define IWL_MAX_BAID 8
#define IWL_MAX_BAID_OLD 4
#define IWL_RX_REORDER_DATA_INVALID_BAID -1
#define SMP_CACHE_BYTES 64
#define ALIGN(n,b) (((n)+(b)-1)&~((b)-1))
#define BUILD_BUG_ON(n) _Static_assert(!(n),"alignment")
#define IWL_WARN(...)
#define IWL_DEBUG_HT(...)
#define lockdep_assert_held(...)
#define test_bit(...) false
#define jiffies 1
#define timer_setup(...)
#define mod_timer(...)
#define timer_shutdown_sync(...)
#define iwl_mvm_sta_fw_id_mask(...) 1
#define iwl_mvm_init_reorder_buffer(...)
#define iwl_mvm_free_reorder(...)
#define WARN_ON(x) (x)
#define rcu_access_pointer(x) (x)
#define rcu_assign_pointer(x,y) ((x)=(y))
#define RCU_INIT_POINTER(x,y) ((x)=(y))
static int fail, fw, calls, early, deferred;
#define iwl_mvm_fw_baid_op(...) (++calls,fw)
#define kvzalloc(size,flags) (fail ? NULL : calloc(1,size))
#define kvfree(p) do {early++; free(p);} while(0)
#define kvfree_rcu(p,h) do {assert(!*(p)->rcu_ptr); deferred++; free(p);} while(0)
""" + func + r"""
int main(void){
 for(int q=1;q<=8;q*=2) for(int n=64;n<=256;n*=2){
  struct trans t={{q}};
  struct iwl_mvm m={.trans=&t};
  struct ieee80211_sta s={0};
  calls=early=deferred=0;
  fail=1;
  assert(iwl_mvm_sta_rx_agg(&m,&s,0,0,true,n,0)==-ENOMEM);
  assert(!calls && !m.rx_ba_sessions);
  fail=0; fw=-EIO;
  assert(iwl_mvm_sta_rx_agg(&m,&s,0,0,true,n,0)==-EIO);
  assert(early==1 && !m.baid_map[0]);
  fw=0;
  assert(!iwl_mvm_sta_rx_agg(&m,&s,0,0,true,n,0));
  assert(m.rx_ba_sessions==1 && m.baid_map[0]);
  assert(!iwl_mvm_sta_rx_agg(&m,&s,0,0,false,n,0));
  assert(!m.rx_ba_sessions && !m.baid_map[0] && deferred==1 && early==1);
 }
}
"""
Path("../rx-ba-test.c").write_text(code)
subprocess.run(["gcc","-O2","-fsanitize=undefined","-fno-sanitize-recover",
                "-Werror=implicit-function-declaration","../rx-ba-test.c","-o","../rx-ba-test"],check=True)
subprocess.run(["../rx-ba-test"],check=True)
print("PASS iwlmvm RX BA: 12 combinations x 4 paths (mock firmware and allocator)")
