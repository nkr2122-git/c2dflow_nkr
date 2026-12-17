import random, gzip
random.seed(0)
# tech LEF
L=['VERSION 5.8 ;','BUSBITCHARS "[]" ;','DIVIDERCHAR "/" ;','UNITS','  DATABASE MICRONS 4000 ;','END UNITS','MANUFACTURINGGRID 0.001 ;',
'SITE asap7sc7p5t','  CLASS CORE ;','  SIZE 0.054 BY 0.27 ;','END asap7sc7p5t','']
for i in range(1,10):
    d='HORIZONTAL' if i%2 else 'VERTICAL'
    L+= [f'LAYER M{i}','  TYPE ROUTING ;',f'  DIRECTION {d} ;','  PITCH 0.036 ;','  WIDTH 0.018 ;', '  RESISTANCE RPERSQ 2.0 ;' if i!=3 else '  # no rc', f'END M{i}','']
    if i<9:
        L+=[f'LAYER V{i}','  TYPE CUT ;','  SPACING 0.018 ;','  WIDTH 0.018 ;',f'END V{i}','']
for i in range(1,9):
    L+=[f'VIA VIA{i}{i+1} DEFAULT',f'  LAYER M{i} ;','    RECT -0.01 -0.01 0.01 0.01 ;',f'  LAYER V{i} ;','    RECT -0.009 -0.009 0.009 0.009 ;',f'  LAYER M{i+1} ;','    RECT -0.01 -0.01 0.01 0.01 ;',f'END VIA{i}{i+1}','']
L+=['VIARULE M1_M2 GENERATE','  LAYER M1 ;','    ENCLOSURE 0 0 ;','  LAYER M2 ;','    ENCLOSURE 0 0 ;','  LAYER V1 ;','    RECT -0.009 -0.009 0.009 0.009 ;','    SPACING 0.036 BY 0.036 ;','END M1_M2','','END LIBRARY']
open('tech.lef','w').write('\n'.join(L)+'\n')
cells={'INVx1_ASAP7_75t_R':2,'NAND2xp33_ASAP7_75t_R':3,'DFFHQNx1_ASAP7_75t_R':20,'BUFx2_ASAP7_75t_R':4}
M=['VERSION 5.8 ;','BUSBITCHARS "[]" ;','DIVIDERCHAR "/" ;','']
for c,w in cells.items():
    M+=[f'MACRO {c}','  CLASS CORE ;','  ORIGIN 0 0 ;',f'  SIZE {w*0.054:.3f} BY 0.27 ;','  SITE asap7sc7p5t ;','  PIN A','    DIRECTION INPUT ;','    PORT','      LAYER M1 ;','        RECT 0.01 0.05 0.03 0.2 ;','    END','  END A','  PIN Y','    PORT','      LAYER M1 ;','        RECT 0.04 0.05 0.05 0.2 ;','    END','  END Y','  OBS','    LAYER M1 ;','      RECT 0 0 0.05 0.02 ;','  END',f'END {c}','']
M+=['END LIBRARY']
open('cells.lef','w').write('\n'.join(M)+'\n')
# DEF: 6000 cells on 2D die at ~60% util
N=6000; dbu=4000; sw=216; rh=1080
names=list(cells)
inst=[(f'g{i}' if i%7 else f'u_core\\[{i}\\]', random.choice(names)) for i in range(N)]
tot=sum(cells[m]*sw for _,m in inst)*rh
side=int((tot/0.6)**0.5); nrows=side//rh; nsites=side//sw
die=(0,0,nsites*sw+2*dbu,nrows*rh+2*dbu)
D=['VERSION 5.8 ;','DIVIDERCHAR "/" ;','BUSBITCHARS "[]" ;','DESIGN top ;',f'UNITS DISTANCE MICRONS {dbu} ;','',f'DIEAREA ( 0 0 ) ( {die[2]} {die[3]} ) ;','']
for r in range(nrows):
    D.append(f'ROW CORE_ROW_{r} asap7sc7p5t {dbu} {dbu+r*rh} {"N" if r%2==0 else "FS"} DO {nsites} BY 1 STEP {sw} 0 ;')
D+=['',f'COMPONENTS {N} ;']
pos={}
# random legal-ish placement (overlap ok for test)
for n,m in inst:
    x=dbu+random.randrange(nsites-25)*sw; y=dbu+random.randrange(nrows)*rh; pos[n]=(x,y)
    D.append(f'- {n} {m} + PLACED ( {x} {y} ) N ;')
D+=['END COMPONENTS','','PINS 2 ;','- clk + NET clk + DIRECTION INPUT + USE SIGNAL','  + LAYER M4 ( -50 0 ) ( 50 200 )','  + PLACED ( 20000 0 ) N ;',
'- out + NET out + DIRECTION OUTPUT + USE SIGNAL','  + LAYER M4 ( -50 0 ) ( 50 200 )','  + PLACED ( 30000 0 ) N ;','END PINS','']
# nets: local connectivity
nets=[]
srt=sorted(inst,key=lambda t:(pos[t[0]][0]//20000,pos[t[0]][1]))
for i in range(N):
    k=random.choice([2,2,3,4])
    j=min(N-1,i+random.randint(1,30))
    nets.append([srt[i][0]]+[srt[min(N-1,j+q)][0] for q in range(k-1)])
D.append(f'NETS {len(nets)+2} ;')
for i,n in enumerate(nets):
    D.append(f'- n{i} '+' '.join(f'( {a} {"Y" if q==0 else "A"} )' for q,a in enumerate(n))+'\n  + ROUTED M2 ( 1 2 ) ( 3 * ) ;')
D.append('- clk ( PIN clk ) '+' '.join(f'( {a} A )' for a,m in inst if m.startswith('DFF'))+' ;')
D.append('- out ( PIN out ) ( g1 Y ) ;')
D+=['END NETS','','END DESIGN']
open('c2d.def','w').write('\n'.join(D)+'\n')
V=['module top (clk, out);','  input clk; output out;']
for n,m in inst:
    vn = n.replace('\\','')
    vn = '\\'+vn+' ' if '[' in vn else vn
    V.append(f'  {m} {vn}(.A (x), .Y (y));')
V.append('endmodule')
open('c2d.v','w').write('\n'.join(V)+'\n')
lib='library (asap7sc7p5t_TEST) {\n  time_unit : "1ps";\n'+''.join(f'  cell ({c}) {{\n    area : 1.0;\n  }}\n' for c in cells)+'}\n'
gzip.open('test.lib.gz','wt').write(lib)
print('die',die,'rows',nrows,'sites',nsites)
