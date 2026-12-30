const M=require('../drenaje/motor.js'),fs=require('fs'),A=require('assert');const ok=(a,b,t,n)=>{const m=Math.abs(a-b)<=t;console.log(m?'bien ':'MAL  ',n,a.toFixed(4),'~',b);if(!m)process.exitCode=1};
// a mano: Pd=100, P0=20 -> x=5: 4*28/256
ok(M.escorrentia(100,20),4*28/256,1e-12,'C');ok(M.Fa(9,1),9,1e-9,'Fa(1h)=I1/Id');ok(M.Fa(9,24),1.13,.01,'Fa(24h)=kb');ok(M.KA(10),1-1/15,1e-12,'KA');
ok(M.tcCauce(1,.01),.3*Math.pow(.01,-.19),1e-12,'tc');
// tubo lleno 1 m, 1 %, n .013 (tablas: 2,40 m3/s)
ok(M.uniforme({f:'tubo',D:1},1,.01,.013).cap,2.398,.01,'tubo lleno');
ok(M.uniforme({f:'tubo',D:1},1.199,.01,.013).y,.5,.002,'medio lleno a Q/2');
{const s={f:'tri',b:1.5,h:.375},u=M.uniforme(s,.2,.02,.015),S=2*u.y**2,p=2*u.y*Math.sqrt(5);ok(S*(S/p)**(2/3)*Math.sqrt(.02)/.015,.2,1e-6,'cuneta')}
{const y=M.critico({f:'marco',B:2,H:2},4);ok(y,Math.cbrt(4/9.81),1e-4,'critico marco')}
// HDS-5 abaco 1: D=42", Q=120 cfs, arista viva -> HW/D 2,5
{const D=1.0668,r=M.odt({s:{f:'tubo',D},n:.012,J:0.0,L:1},120*.0283168);ok(r.entrada/D,2.5,.08,'HDS-5 abaco 1')}
// plano inclinado con vaguada en V: cuenca exacta
{const nx=41,ny=61,g={x0:0,y0:0,dx:5,nx,ny,z:new Float32Array(nx*ny)};for(let j=0;j<ny;j++)for(let i=0;i<nx;i++)g.z[j*nx+i]=j*.5+Math.abs(i-20)*1;const D=M.drena(g),c=M.cuenca(g,D,100,50,2);console.log('V',c.A,M.area(c.pts),c.L,c.J.toFixed(3),c.punto,c.borde);ok(M.area(c.pts),c.A,1e-6,'contorno=celdas');
let mx=0;for(let k=0;k<nx*ny;k++)if(D.dir[k]<0)mx+=D.ac[k];ok(mx,nx*ny,0,'toda la malla desagua')}
{const g={x0:0,y0:0,dx:1,nx:101,ny:101,z:new Float32Array(101*101)};for(let j=0;j<101;j++)for(let i=0;i<101;i++)g.z[j*101+i]=-Math.hypot(i-50,j-50);const c=M.curvas(g,10).find(q=>Math.abs(q.z+30)<1e-6);ok(M.area(c.p),Math.PI*900,8,'curva circular');console.log('curvas',M.curvas(g,10).length)}
// cuneta: balance de áreas
{const p=[0,1,2,3,4].map(i=>({x:i*20,y:0,z:[10,9.6,9.2,9.5,9.9][i],wp:5,wt:5})),r=M.cuneta(p,{f:'tri',b:1.5,h:.375},.015,{P0p:1,P0t:20,Pd:100,i1:9,tdif:5});console.log(r.T.map(t=>[t.sg,(t.Q*1000).toFixed(2),t.y.toFixed(3),t.v.toFixed(2)].join(' ')),r.bajos);A(r.bajos.length===1&&r.bajos[0].k===2);const q=M.racional([{A:1e-4,P0:1},{A:1e-4,P0:20}],5/60,100,9);ok(r.T[0].Q,q.Q,1e-12,'primer tramo')}
console.log(M.recorta([[0,0],[10,0]],false,[[[3,-1],[3,1]],[[7,-1],[7,1]]],[5,0]),M.paralela([[0,0],[10,0],[10,10]],1),M.recorta([[0,0],[10,0],[10,10],[0,10]],true,[[[5,-1],[5,11]]],[9,5]));
const e=JSON.parse(fs.readFileSync(__dirname+'/../drenaje/ejemplo.json')),t=e.ter,z=new Uint16Array(Uint8Array.from(Buffer.from(t.cm,'base64')).buffer),g={...t,z:Float32Array.from(z,v=>v/100)};let q=Date.now();const D=M.drena(g);console.log('drena',Date.now()-q,'ms');q=Date.now();const K=M.curvas(g,1);console.log('curvas',K.length,Date.now()-q);const c=M.cauces(g,D,1e4);console.log('cauces',c.length);
const d=M.dxf([{n:'Cunetas ñ',c:'#4fd1b5'}],[{t:'pl',capa:'Cunetas ñ',pts:[[1,2,3],[4,5,6]]},{t:'pl',capa:'Cunetas ñ',cer:1,pts:[[1,2],[4,5],[9,9]]},{t:'circ',capa:'Cunetas ñ',c:[1,1],r:2},{t:'txt',capa:'Cunetas ñ',p:[1,1],h:2,s:'Ø 1.800 ñ'}]);const l=M.leeDXF(d);console.log(l.capas,l.ents.length);
