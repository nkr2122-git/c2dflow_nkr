"""Checks f2f_spef.py and f2f_rc.py on a tiny hand-made SPEF and NLDM Liberty.
Run from an empty directory: python3 f2f_test.py <path to py/>"""
import csv
import gzip
import os
import subprocess
import sys

P = sys.argv[1]
# Liberty: delay = 10 ps + 2 ps/fF * load  -> R_eff = 2 kohm / 0.69 = 2899 ohm
lib = """library (t) {
  time_unit : "1ps";
  capacitive_load_unit (1, ff);
  lu_table_template (delay_template_3x3) {
    variable_1 : input_net_transition;
    variable_2 : total_output_net_capacitance;
    index_1 ("5, 20, 80");
    index_2 ("1, 4, 16");
  }
  cell (INVx1_ASAP7_75t_R) {
    pin (Y) { direction : output;
      timing () { related_pin : "A";
        cell_rise (delay_template_3x3) {
          values ("12, 18, 42", "12, 18, 42", "12, 18, 42");
        }
        cell_fall (delay_template_3x3) {
          index_2 ("1, 2, 3");
          values ("12, 14, 16", "12, 14, 16", "12, 14, 16");
        }
      }
    }
  }
}
"""
gzip.open("t.lib.gz", "wt").write(lib)
spef = """*SPEF "IEEE 1481-1998"
*DESIGN "top"
*T_UNIT 1 NS
*C_UNIT 1 PF
*R_UNIT 1 OHM
*L_UNIT 1 HENRY

*NAME_MAP
*1 n1
*2 u1
*3 u2
*4 n\\[2\\]

*D_NET *1 0.005
*CONN
*I *2:Y O *D INVx1_ASAP7_75t_R
*I *3:A I *D INVx1_ASAP7_75t_R
*CAP
1 *2:Y 0.001
2 *1:1 0.003
3 *3:A 0.001
*RES
1 *2:Y *1:1 20
2 *1:1 *3:A 30
*END

*D_NET *4 0.002
*CONN
*I *3:Y O *D INVx1_ASAP7_75t_R
*I *2:A I *D INVx1_ASAP7_75t_R
*CAP
1 *3:Y 0.002
*END
"""
open("base.spef", "w").write(spef)
open("f2f_nets.txt", "w").write("# hdr\nn1 2 INVx1_ASAP7_75t_R 5.0 2.0\n"
                                "n\\[2\\] 1 INVx1_ASAP7_75t_R_T 2.0 1.0\n"
                                "float_net 1 INVx1_ASAP7_75t_R inf inf\n")


def run(*args):
    out = subprocess.run([sys.executable, "-I"] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
    print(out.stdout.strip())
    if out.returncode:
        print(out.stderr)
        sys.exit("FAILED: " + " ".join(args))
    return out.stdout


for m in ("C", "R", "RC"):
    run(os.path.join(P, "f2f_spef.py"), "--spef", "base.spef", "--nets", "f2f_nets.txt",
        "--mode", m, "--cap", "0.5", "--res", "100", "--out", f"{m}.spef")
c = open("C.spef").read()
assert "*D_NET *1 0.006" in c, c                    # 0.005 pF + 2 x 0.5 fF
assert "4 *2:Y 0.001" in c                          # cap at driver node
assert "*D_NET *4 0.0025" in c and "2 *3:Y 0.0005" in c
r = open("R.spef").read()
assert "1 *1:900000001 *1:1 20" in r and "3 *2:Y *1:900000001 200" in r, r
assert "*D_NET *1 0.005" in r                       # R mode leaves C alone
assert "*D_NET *4 0.002" in r                       # no RES section -> unchanged
rc = open("RC.spef").read()
assert "*D_NET *1 0.006" in rc and "*1:900000001" in rc
os.makedirs("rc", exist_ok=True)
run(os.path.join(P, "f2f_rc.py"), "--nets", "f2f_nets.txt", "--libs", "t.lib.gz",
    "--res", "0.5", "--cap", "0.2", "--out", "rc")
rows = list(csv.DictReader(open("rc/f2f_rc_pernet.csv")))
r1 = rows[0]
# rise slope 2 ps/fF, fall slope 2 ps/fF -> R = 2e3/0.69
assert abs(float(r1["r_drv_ohm"]) - 2000 / 0.69) < 1, r1
# dT_C = 0.69*R*2*0.2fF = 2*0.2*2 ps = 0.8 ps ; dT_R = 0.69*2*0.5*5fF = 0.00345 ps
assert abs(float(r1["dT_C_ps"]) - 0.8) < 1e-3, r1
assert abs(float(r1["dT_R_ps"]) - 0.00345) < 1e-5, r1
assert rows[1]["driver"].endswith("_T")
print("f2f_test OK")
