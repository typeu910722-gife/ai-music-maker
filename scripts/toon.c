// 動畫上色器＋底片重投影。gcc -O3 -march=native -ffast-math -fopenmp -shared -fPIC toon.c -o toon.so -lm
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
typedef struct { const uint8_t *px; int w, h; float f[3]; int mode, type; float cut; int ink; } Mat;   // mode 0 不透明 1 遮罩 2 半透明；type 0 布 1 皮膚 2 臉 3 頭髮 4 眼睛 5 眼睛亮點 6 金屬 7 鏡片
typedef struct { float pos[3], R[9]; float f, cx, cy; int W, H; } Cam;                                  // R 三列 = 右、上、前
typedef struct { float key[3], back[3], fill[3], seat[3], eye[3]; float ck[3], cb[3], cf[3], cs[3], ce[3]; float amb[3], gnd[3]; float head[3]; float sbias; float expo; } Lit;
#define DOT(a,b) ((a)[0]*(b)[0]+(a)[1]*(b)[1]+(a)[2]*(b)[2])
static inline float cl(float x){return x<0?0:x>1?1:x;}
static inline float ss(float a,float b,float x){x=cl((x-a)/(b-a));return x*x*(3-2*x);}
static float LIN[256]; static uint8_t ENC[4097]; static int init_;
static void ini(){ if(init_)return; for(int i=0;i<256;i++){float c=i/255.f;LIN[i]=c<=.04045f?c/12.92f:powf((c+.055f)/1.055f,2.4f);} for(int i=0;i<=4096;i++){float c=i/4096.f;c=c<=.0031308f?c*12.92f:1.055f*powf(c,1/2.4f)-.055f;ENC[i]=(uint8_t)(c*255+.5f);} init_=1; }
static inline void tex(const Mat*m,float u,float v,float*o){
  u-=floorf(u);v-=floorf(v);float x=u*m->w-.5f,y=v*m->h-.5f;int a=(int)floorf(x),b=(int)floorf(y);float fx=x-a,fy=y-b;
  int a1=(a+1+m->w)%m->w,b1=(b+1+m->h)%m->h;a=(a+m->w)%m->w;b=(b+m->h)%m->h;
  const uint8_t*p=m->px+4*(b*m->w+a),*q=m->px+4*(b*m->w+a1),*r=m->px+4*(b1*m->w+a),*s=m->px+4*(b1*m->w+a1);
  float w0=(1-fx)*(1-fy),w1=fx*(1-fy),w2=(1-fx)*fy,w3=fx*fy;
  for(int c=0;c<3;c++)o[c]=(LIN[p[c]]*w0+LIN[q[c]]*w1+LIN[r[c]]*w2+LIN[s[c]]*w3)*m->f[c];
  o[3]=(p[3]*w0+q[3]*w1+r[3]*w2+s[3]*w3)/255.f; }
static float *SM; static float smB[9], smO[3], smS; static int SN=1024;
static void shadow_map(int nt,const float*P,const int*mt,const Mat*M,const Lit*L){
  if(!SM)SM=malloc(sizeof(float)*SN*SN); for(int i=0;i<SN*SN;i++)SM[i]=1e9f;
  float c[3]={L->head[0],L->head[1],L->head[2]-.75f},d[3]={c[0]-L->key[0],c[1]-L->key[1],c[2]-L->key[2]};float n=sqrtf(DOT(d,d));for(int i=0;i<3;i++)d[i]/=n;
  float u[3]={d[1],-d[0],0};n=sqrtf(DOT(u,u))+1e-6f;for(int i=0;i<3;i++)u[i]/=n;float v[3]={u[1]*d[2]-u[2]*d[1],u[2]*d[0]-u[0]*d[2],u[0]*d[1]-u[1]*d[0]};
  memcpy(smB,u,12);memcpy(smB+3,v,12);memcpy(smB+6,d,12);memcpy(smO,c,12);smS=SN/2.6f;
  for(int t=0;t<nt;t++){ if(M[mt[t]].mode==2||M[mt[t]].type>=4)continue; float q[3][3];
    for(int k=0;k<3;k++){const float*p=P+9*t+3*k;float e[3]={p[0]-smO[0],p[1]-smO[1],p[2]-smO[2]};q[k][0]=DOT(e,smB)*smS+SN/2;q[k][1]=DOT(e,smB+3)*smS+SN/2;q[k][2]=DOT(e,smB+6);}
    float A=(q[1][0]-q[0][0])*(q[2][1]-q[0][1])-(q[2][0]-q[0][0])*(q[1][1]-q[0][1]);if(fabsf(A)<1e-6f)continue;
    int x0=fmaxf(0,floorf(fminf(q[0][0],fminf(q[1][0],q[2][0])))),x1=fminf(SN-1,ceilf(fmaxf(q[0][0],fmaxf(q[1][0],q[2][0])))),y0=fmaxf(0,floorf(fminf(q[0][1],fminf(q[1][1],q[2][1])))),y1=fminf(SN-1,ceilf(fmaxf(q[0][1],fmaxf(q[1][1],q[2][1]))));
    for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){float px=x+.5f,py=y+.5f;float a=((q[1][0]-px)*(q[2][1]-py)-(q[2][0]-px)*(q[1][1]-py))/A,b=((q[2][0]-px)*(q[0][1]-py)-(q[0][0]-px)*(q[2][1]-py))/A,c2=1-a-b;if(a<0||b<0||c2<0)continue;float z=a*q[0][2]+b*q[1][2]+c2*q[2][2];float*s=SM+y*SN+x;if(z<*s)*s=z;} } }
static float shade(const float*p,float bias){float e[3]={p[0]-smO[0],p[1]-smO[1],p[2]-smO[2]};float x=DOT(e,smB)*smS+SN/2,y=DOT(e,smB+3)*smS+SN/2,z=DOT(e,smB+6)-bias;float s=0;
  for(int j=-2;j<=2;j++)for(int i=-2;i<=2;i++){int a=(int)(x+i*1.25f),b=(int)(y+j*1.25f);if(a<0||b<0||a>=SN||b>=SN){s+=1;continue;}s+=SM[b*SN+a]>z;}return s/25;}
static inline void dirto(const float*l,const float*p,float*d){for(int i=0;i<3;i++)d[i]=l[i]-p[i];float n=1/sqrtf(DOT(d,d)+1e-9f);for(int i=0;i<3;i++)d[i]*=n;}
static void lit(const Mat*m,const Lit*L,const float*c,const float*p,const float*nn,const float*V,float*o){
  float n[3]={nn[0],nn[1],nn[2]};
  if(m->type==2){float s[3]={p[0]-L->head[0],p[1]-L->head[1],p[2]-L->head[2]};float k=1/sqrtf(DOT(s,s)+1e-9f);for(int i=0;i<3;i++)n[i]=n[i]*.35f+s[i]*k*.65f;}      // 臉用球面的法線，陰影邊緣才乾淨
  float k=1/sqrtf(DOT(n,n)+1e-9f);for(int i=0;i<3;i++)n[i]*=k;
  if(m->type==5){for(int i=0;i<3;i++)o[i]=c[i]*1.4f;return;}
  float d[3],h[3];dirto(L->key,p,d);float nk=DOT(n,d);float sh=m->type>=4?1:shade(p,L->sbias*(m->type==2?1.7f:1));if(m->type==2)sh=.55f+.45f*sh; float K=m->type==2||m->type==1?ss(.0f,.07f,nk)*sh:ss(-.02f,.09f,nk)*sh; if(m->type==4)K=.8f;
  dirto(L->fill,p,d);float F=cl(DOT(n,d)*.5f+.5f);F*=F;dirto(L->seat,p,d);float S=cl(DOT(n,d)*.5f+.5f);S*=S;dirto(L->eye,p,d);float E=cl(DOT(n,d)*.6f+.4f);
  dirto(L->back,p,d);float nb=DOT(n,d),nv=cl(DOT(n,V));float rim=powf(1-nv,2.6f)*ss(-.35f,.35f,nb);float B=ss(.0f,.18f,nb);
  if(m->type==7){float g=powf(cl(1-nv),3)*.5f+powf(cl(DOT(n,d)),24)*.8f;for(int i=0;i<3;i++)o[i]=c[i]*(.35f+L->amb[i]*1.5f+L->ck[i]*.35f)+g*(.4f*L->cb[i]+.4f*L->ck[i]);return;}
  if(m->type==6){float r[3];for(int i=0;i<3;i++)r[i]=2*DOT(n,V)*n[i]-V[i];float sky=ss(-.25f,.05f,r[2])*(1-ss(.25f,.75f,r[2])),hi=ss(.55f,.9f,r[2]);dirto(L->key,p,d);float a=powf(cl(DOT(r,d)),14);dirto(L->back,p,d);float b=powf(cl(DOT(r,d)),8);
    for(int i=0;i<3;i++)o[i]=c[i]*(.05f+L->amb[i]*.8f+sky*(.22f+.35f*L->ck[i])+hi*.30f)+a*L->ck[i]*2.2f+b*L->cb[i]*1.3f+rim*L->cb[i]*.4f;return;}
  float up=n[2]*.5f+.5f; float sp=0;
  if(m->type==3){                                                                                       // 光澤環：頭頂一圈亮帶，照髮絲斷開
    float s[3]={p[0]-L->head[0],p[1]-L->head[1],p[2]-L->head[2]};float q=1/sqrtf(DOT(s,s)+1e-9f);for(int i=0;i<3;i++)s[i]*=q;float lum=(c[0]*.3f+c[1]*.6f+c[2]*.1f);
    float el=s[2]*.86f+.5f*DOT(s,V)*.55f+(lum-.10f)*.9f; float ring=ss(.70f,.76f,el)*(1-ss(.84f,.90f,el))*ss(.05f,.5f,DOT(s,V)); sp=ring*(.35f+.65f*sh)*.42f; }
  if(m->type==0){dirto(L->key,p,d);for(int i=0;i<3;i++)h[i]=d[i]+V[i];float q=1/sqrtf(DOT(h,h)+1e-9f);for(int i=0;i<3;i++)h[i]*=q;sp=powf(cl(DOT(n,h)),60)*.05f*sh;}
  float edge=(m->type==1||m->type==2)?K*(1-K)*4*.16f:0;                                                 // 明暗交界的暖紅

  if(m->type==4){B=0;rim*=.2f;}
  if(m->type==0&&DOT(n,V)<-.04f){K*=.25f;B=0;rim=0;}                                                      // 看到布的裡面：當成陰影，才不會亮出一塊
  static const float st[8][3]={{.80f,.80f,1.06f},{1.02f,.70f,.80f},{1.04f,.74f,.84f},{.92f,.78f,1.12f},{1,1,1},{1,1,1},{1,1,1},{1,1,1}};
  for(int i=0;i<3;i++){float a=(L->gnd[i]*(1-up)+L->amb[i]*up)*(st[m->type][i]*(1-K)+K);
    o[i]=c[i]*(a+L->ck[i]*K+L->cf[i]*F+L->cs[i]*S+L->ce[i]*E+L->cb[i]*B*.55f)+L->cb[i]*rim*(.16f+c[i]*.95f)+sp*(m->type==3?(c[i]*2.2f+.16f)*(L->ck[i]+.35f*L->cf[i]+.12f):L->ck[i])+(i==0?edge*c[0]:i==2?-edge*.10f*c[2]:-edge*.28f*c[1]); } }
// 把演員畫成 RGBA（預乘、線性）＋深度。mir=1 畫地面倒影，clipz 以下不畫
void toon(int nt,const float*P,const float*N,const float*U,const int*mt,const Mat*M,const Cam*C,const Lit*L,float ink,int mir,float*rgba,float*zb,int do_shadow){
  ini(); int W=C->W,H=C->H; if(do_shadow)shadow_map(nt,P,mt,M,L);
  #pragma omp parallel for
  for(int i=0;i<W*H;i++){zb[i]=1e9f;rgba[4*i]=rgba[4*i+1]=rgba[4*i+2]=rgba[4*i+3]=0;}
  float*S=malloc(sizeof(float)*nt*9*2);
  for(int pass=0;pass<3;pass++){ // 0 不透明/遮罩 1 描邊 2 半透明
    #pragma omp parallel for schedule(static)
    for(int t=0;t<nt;t++)for(int k=0;k<3;k++){float p[3]={P[9*t+3*k],P[9*t+3*k+1],P[9*t+3*k+2]};const float*n=N+9*t+3*k;
      if(pass==1){float e[3]={p[0]-C->pos[0],p[1]-C->pos[1],p[2]-C->pos[2]};float z=sqrtf(DOT(e,e));float w=ink*fminf(1.6f,fmaxf(.25f,z*.30f))*(M[mt[t]].type==3?.50f:.85f);for(int i=0;i<3;i++)p[i]+=n[i]*w;}
      if(mir)p[2]=-p[2]; float e[3]={p[0]-C->pos[0],p[1]-C->pos[1],p[2]-C->pos[2]};float*s=S+9*t+3*k;float z=DOT(e,C->R+6);s[2]=z;z=z>.02f?z:.02f;s[0]=C->cx+C->f*DOT(e,C->R)/z;s[1]=C->cy-C->f*DOT(e,C->R+3)/z;}
    #pragma omp parallel
    {
    int id=0,nth=1;
    #ifdef _OPENMP
    extern int omp_get_thread_num(void);extern int omp_get_num_threads(void);id=omp_get_thread_num();nth=omp_get_num_threads();
    #endif
    for(int t=0;t<nt;t++){ const Mat*m=M+mt[t]; if((pass==2)!=(m->mode==2))if(pass!=1)continue; if(pass==1&&!m->ink)continue; if(mir&&pass==1)continue;
      float*a=S+9*t,*b=a+3,*c=a+6; if(a[2]<.05f||b[2]<.05f||c[2]<.05f)continue;
      float A=(b[0]-a[0])*(c[1]-a[1])-(c[0]-a[0])*(b[1]-a[1]); if(fabsf(A)<1e-7f)continue; int front=(A<0)^mir; if(pass==1&&front)continue;
      int x0=fmaxf(0,floorf(fminf(a[0],fminf(b[0],c[0])))),x1=fminf(W-1,ceilf(fmaxf(a[0],fmaxf(b[0],c[0])))),y0=fmaxf(0,floorf(fminf(a[1],fminf(b[1],c[1])))),y1=fminf(H-1,ceilf(fmaxf(a[1],fmaxf(b[1],c[1]))));
      if(x1<x0||y1<y0)continue; float iA=1/A,ia=1/a[2],ib=1/b[2],ic=1/c[2];
      for(int y=y0;y<=y1;y++){ if(((y>>3)%nth)!=id)continue;
        for(int x=x0;x<=x1;x++){float px=x+.5f,py=y+.5f;float w0=((b[0]-px)*(c[1]-py)-(c[0]-px)*(b[1]-py))*iA,w1=((c[0]-px)*(a[1]-py)-(a[0]-px)*(c[1]-py))*iA,w2=1-w0-w1;if(w0<0||w1<0||w2<0)continue;
          w0*=ia;w1*=ib;w2*=ic;float z=1/(w0+w1+w2);int i=y*W+x; if(z>=zb[i]+(pass==2?.004f:0))continue; w0*=z;w1*=z;w2*=z;
          const float*u=U+6*t;float T[4];tex(m,u[0]*w0+u[2]*w1+u[4]*w2,u[1]*w0+u[3]*w1+u[5]*w2,T); if(m->mode==1&&T[3]<m->cut)continue; if(m->mode==2&&T[3]<.004f)continue;
          float p[3],n[3];const float*Q=P+9*t,*Nn=N+9*t;for(int k=0;k<3;k++){p[k]=Q[k]*w0+Q[3+k]*w1+Q[6+k]*w2;n[k]=Nn[k]*w0+Nn[3+k]*w1+Nn[6+k]*w2;}
          if(mir&&p[2]<.004f)continue;
          float*o=rgba+4*i; if(pass==1){ if(m->mode==1&&T[3]<.5f)continue; for(int k=0;k<3;k++)o[k]=T[k]*.045f+(k==2?.0045f:.0025f);o[3]=1;zb[i]=z;continue;}
          float V[3]={C->pos[0]-p[0],C->pos[1]-p[1],(mir?-C->pos[2]:C->pos[2])-p[2]};float q=1/sqrtf(DOT(V,V));for(int k=0;k<3;k++)V[k]*=q; if(DOT(n,V)<0&&!front&&M[mt[t]].type!=0)for(int k=0;k<3;k++)n[k]=-n[k];
          float R[3];lit(m,L,T,p,n,V,R);
          if(pass==2){float al=T[3];for(int k=0;k<3;k++)o[k]=o[k]*(1-al)+R[k]*al;o[3]=o[3]+al*(1-o[3]);if(zb[i]>1e8f&&al>.5f)zb[i]=z;}
          else{for(int k=0;k<3;k++)o[k]=R[k];o[3]=1;zb[i]=z;} } } }
    } }
  free(S); }
// 演員投在地上的影子（從某盞燈看過去壓扁到地面）
void ground_shadow(int nt,const float*P,const int*mt,const Mat*M,const float*l,const Cam*C,float gz,float*out){
  int W=C->W,H=C->H; memset(out,0,sizeof(float)*W*H);
  for(int t=0;t<nt;t++){ if(M[mt[t]].mode==2||M[mt[t]].type>=4)continue; float s[3][3];int bad=0;
    for(int k=0;k<3;k++){const float*p=P+9*t+3*k;float d=l[2]-p[2];if(d<.05f){bad=1;break;}float q=(l[2]-gz)/d;float w[3]={l[0]+(p[0]-l[0])*q,l[1]+(p[1]-l[1])*q,gz};float e[3]={w[0]-C->pos[0],w[1]-C->pos[1],w[2]-C->pos[2]};float z=DOT(e,C->R+6);if(z<.05f){bad=1;break;}s[k][0]=C->cx+C->f*DOT(e,C->R)/z;s[k][1]=C->cy-C->f*DOT(e,C->R+3)/z;}
    if(bad)continue;float A=(s[1][0]-s[0][0])*(s[2][1]-s[0][1])-(s[2][0]-s[0][0])*(s[1][1]-s[0][1]);if(fabsf(A)<1e-7f)continue;
    int x0=fmaxf(0,floorf(fminf(s[0][0],fminf(s[1][0],s[2][0])))),x1=fminf(W-1,ceilf(fmaxf(s[0][0],fmaxf(s[1][0],s[2][0])))),y0=fmaxf(0,floorf(fminf(s[0][1],fminf(s[1][1],s[2][1])))),y1=fminf(H-1,ceilf(fmaxf(s[0][1],fmaxf(s[1][1],s[2][1]))));
    for(int y=y0;y<=y1;y++)for(int x=x0;x<=x1;x++){float px=x+.5f,py=y+.5f;float a=((s[1][0]-px)*(s[2][1]-py)-(s[2][0]-px)*(s[1][1]-py))/A,b=((s[2][0]-px)*(s[0][1]-py)-(s[0][0]-px)*(s[2][1]-py))/A;if(a<-.01f||b<-.01f||a+b>1.01f)continue;out[y*W+x]=1;} } }
// 把一張底片（顏色＋深度）搬到新的攝影機位置
void warp(const float*src,const float*dep,const Cam*A,const Cam*B,float*out,float*zb,float*tmpu){
  int w=A->W,h=A->H,W=B->W,H=B->H;
  #pragma omp parallel for
  for(int i=0;i<W*H;i++){zb[i]=1e9f;tmpu[2*i]=-1;}
  float M[9],T[3]; float d[3]={A->pos[0]-B->pos[0],A->pos[1]-B->pos[1],A->pos[2]-B->pos[2]};
  for(int r=0;r<3;r++){for(int c=0;c<3;c++)M[3*r+c]=DOT(B->R+3*r,A->R+3*c);T[r]=DOT(B->R+3*r,d);}
  for(int y=0;y<h;y++)for(int x=0;x<w;x++){float z=dep[y*w+x];if(z>5000)z=5000;float cx=(x+.5f-A->cx)/A->f*z,cy=-(y+.5f-A->cy)/A->f*z;
    float X=M[0]*cx+M[1]*cy+M[2]*z+T[0],Y=M[3]*cx+M[4]*cy+M[5]*z+T[1],Z=M[6]*cx+M[7]*cy+M[8]*z+T[2];if(Z<.05f)continue;
    float u=B->cx+B->f*X/Z,v=B->cy-B->f*Y/Z,s=(B->f/Z)/(A->f/z);
    float zr=(x+1<w)?dep[y*w+x+1]:z,zd=(y+1<h)?dep[(y+1)*w+x]:z; float rr=fminf(3.0f,.5f*s+.55f);
    int x0=(int)ceilf(u-rr-.5f),x1=(int)floorf(u+rr-.5f),y0=(int)ceilf(v-rr-.5f),y1=(int)floorf(v+rr-.5f); if(x1<0||y1<0||x0>=W||y0>=H)continue; if(x0<0)x0=0;if(y0<0)y0=0;if(x1>=W)x1=W-1;if(y1>=H)y1=H-1; (void)zr;(void)zd;
    for(int j=y0;j<=y1;j++)for(int i=x0;i<=x1;i++){int q=j*W+i;float dx=i+.5f-u,dy=j+.5f-v;float pen=Z*(1+.0015f*(dx*dx+dy*dy)); if(pen<zb[q]){zb[q]=pen;tmpu[2*q]=x+dx/s;tmpu[2*q+1]=y+dy/s;}} }
  #pragma omp parallel for
  for(int i=0;i<W*H;i++){float*o=out+3*i;if(tmpu[2*i]<-.9f&&zb[i]>1e8f){o[0]=o[1]=o[2]=0;continue;}float x=fminf(w-1.001f,fmaxf(0,tmpu[2*i])),y=fminf(h-1.001f,fmaxf(0,tmpu[2*i+1]));int a=x,b=y;float fx=x-a,fy=y-b;const float*p=src+3*(b*w+a),*q=p+3*w;for(int c=0;c<3;c++)o[c]=(p[c]*(1-fx)+p[c+3]*fx)*(1-fy)+(q[c]*(1-fx)+q[c+3]*fx)*fy;} }
void blend2(int n,const float*a,const float*za,const float*b,const float*zb,float k,float*o,float*zo){
  #pragma omp parallel for
  for(int i=0;i<n;i++){int va=za[i]<1e8f,vb=zb[i]<1e8f;float w=k; if(va&&vb){float r=za[i]/zb[i]; if(r<.93f)w=k*.15f; else if(r>1.075f)w=1-(1-k)*.15f; zo[i]=w<.5f?za[i]:zb[i];}else if(va){w=0;zo[i]=za[i];}else if(vb){w=1;zo[i]=zb[i];}else{zo[i]=1e9f;o[3*i]=o[3*i+1]=o[3*i+2]=0;continue;}
    for(int c=0;c<3;c++)o[3*i+c]=a[3*i+c]*(1-w)+b[3*i+c]*w;} }
void encode(int n,const float*a,uint8_t*o){ini();
  #pragma omp parallel for
  for(int i=0;i<n;i++){float x=a[i];x=x<0?0:x>1?1:x;o[i]=ENC[(int)(x*4096)];} }
void decode(int n,const uint8_t*a,float*o){ini();
  #pragma omp parallel for
  for(int i=0;i<n;i++)o[i]=LIN[a[i]]; }
