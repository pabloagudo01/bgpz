// bgpz v1 -- lossless structural recompression of MRT TABLE_DUMP_V2 RIB archives.
// Track R research artifact. Single-threaded, deterministic given liblzma version.
#include <lzma.h>
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>
#include <sys/stat.h>

using u8=uint8_t; using u16=uint16_t; using u32=uint32_t; using u64=uint64_t;

static const char MAGIC[8]={'B','G','P','Z','v','1','\0','\0'};
static const u8 VERSION=1;
static const u8 NSTREAMS=9;
enum { S_META=0,S_PEERS,S_TIMES,S_PIDS,S_PROFILES,S_NHDEF,S_NHEXC,S_NHREF,S_RAW };
static const char* SNAME[NSTREAMS]={"meta","peers","times","pids","profiles","nh_defaults","nh_exceptions","nh_refs","raw"};
static const size_t HDR_SIZE=8+1+1+2+8+32+size_t(NSTREAMS)*24;

static inline u16 be16(const u8* p){ return (u16(p[0])<<8)|p[1]; }
static inline u32 be32(const u8* p){ return (u32(p[0])<<24)|(u32(p[1])<<16)|(u32(p[2])<<8)|p[3]; }
static inline u32 le32(const u8* p){ return u32(p[0])|(u32(p[1])<<8)|(u32(p[2])<<16)|(u32(p[3])<<24); }
static inline void put_u16be(u8* p,u16 v){ p[0]=u8(v>>8); p[1]=u8(v); }
static inline void put_u32be(u8* p,u32 v){ p[0]=u8(v>>24); p[1]=u8(v>>16); p[2]=u8(v>>8); p[3]=u8(v); }
static inline void put_u64le(u8* p,u64 v){ for(int i=0;i<8;i++) p[i]=u8(v>>(8*i)); }
static inline u64 get_u64le(const u8* p){ u64 v=0; for(int i=7;i>=0;i--) v=(v<<8)|p[i]; return v; }
static inline u64 zz64(int64_t v){ return (u64(v)<<1) ^ u64(v>>63); }
static inline int64_t unzz64(u64 u){ return int64_t(u>>1) ^ -int64_t(u&1); }

// ---------- SHA-256 ----------
struct Sha256 {
    u32 h[8]; u64 bits=0; u8 buf[64]; size_t blen=0;
    Sha256(){ static const u32 iv[8]={0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19}; memcpy(h,iv,sizeof(h)); }
    static inline u32 rotr(u32 x,int n){ return (x>>n)|(x<<(32-n)); }
    void block(const u8* p){
        static const u32 k[64]={
          0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
          0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
          0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
          0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
          0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
          0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
          0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
          0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
        u32 w[64];
        for(int i=0;i<16;i++) w[i]=be32(p+4*i);
        for(int i=16;i<64;i++){ u32 s0=rotr(w[i-15],7)^rotr(w[i-15],18)^(w[i-15]>>3); u32 s1=rotr(w[i-2],17)^rotr(w[i-2],19)^(w[i-2]>>10); w[i]=w[i-16]+s0+w[i-7]+s1; }
        u32 a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],hh=h[7];
        for(int i=0;i<64;i++){
            u32 S1=rotr(e,6)^rotr(e,11)^rotr(e,25); u32 ch=(e&f)^((~e)&g); u32 t1=hh+S1+ch+k[i]+w[i];
            u32 S0=rotr(a,2)^rotr(a,13)^rotr(a,22); u32 maj=(a&b)^(a&c)^(b&c); u32 t2=S0+maj;
            hh=g; g=f; f=e; e=d+t1; d=c; c=b; b=a; a=t1+t2;
        }
        h[0]+=a; h[1]+=b; h[2]+=c; h[3]+=d; h[4]+=e; h[5]+=f; h[6]+=g; h[7]+=hh;
    }
    void update(const u8* p,size_t n){
        bits += u64(n)*8;
        if(blen){ size_t take=std::min(n,64-blen); memcpy(buf+blen,p,take); blen+=take; p+=take; n-=take; if(blen==64){ block(buf); blen=0; } }
        while(n>=64){ block(p); p+=64; n-=64; }
        if(n){ memcpy(buf,p,n); blen=n; }
    }
    void finish(u8 out[32]){
        u8 pad[72]; size_t plen=(blen<56)?(56-blen):(120-blen); memset(pad,0,plen); pad[0]=0x80;
        u64 b=bits; update(pad,plen);
        u8 lenb[8]; for(int i=0;i<8;i++) lenb[7-i]=u8(b>>(8*i));
        update(lenb,8);
        for(int i=0;i<8;i++){ out[4*i]=u8(h[i]>>24); out[4*i+1]=u8(h[i]>>16); out[4*i+2]=u8(h[i]>>8); out[4*i+3]=u8(h[i]); }
    }
};
static void sha256_buf(const u8* p,size_t n,u8 out[32]){ Sha256 s; s.update(p,n); s.finish(out); }

// ---------- byte buffers / readers ----------
struct Buf {
    std::vector<u8> d;
    void u8v(u8 v){ d.push_back(v); }
    void bytes(const void* p,size_t n){ const u8* q=(const u8*)p; d.insert(d.end(),q,q+n); }
    void u16le(u16 v){ u8 b[2]={u8(v),u8(v>>8)}; bytes(b,2); }
    void u32le(u32 v){ u8 b[4]={u8(v),u8(v>>8),u8(v>>16),u8(v>>24)}; bytes(b,4); }
    void var(u64 v){ while(v>=128){ u8v(u8(v)|128); v>>=7; } u8v(u8(v)); }
    void zz(int64_t v){ var(zz64(v)); }
};
struct Reader {
    const u8* p=nullptr; size_t n=0,pos=0; bool ok=true;
    Reader()=default; Reader(const u8* p_,size_t n_):p(p_),n(n_){}
    bool need(size_t k){ if(!ok||pos+k>n){ok=false;return false;} return true; }
    u8 u8v(){ if(!need(1)) return 0; return p[pos++]; }
    u16 u16le(){ if(!need(2)) return 0; u16 v=u16(p[pos])|(u16(p[pos+1])<<8); pos+=2; return v; }
    u32 u32le(){ if(!need(4)) return 0; u32 v=le32(p+pos); pos+=4; return v; }
    u64 var(){ u64 v=0; int sh=0; while(true){ if(!need(1)) return 0; u8 c=p[pos++]; if(sh>=64){ ok=false; return 0; } v|=u64(c&127)<<sh; if(!(c&128)) break; sh+=7; if(sh>63){ ok=false; return 0; } } return v; }
    int64_t zz(){ return unzz64(var()); }
    const u8* take(size_t k){ if(!need(k)) return nullptr; const u8* q=p+pos; pos+=k; return q; }
    bool done() const { return ok && pos==n; }
};

// ---------- MRT model ----------
struct Comp { u8 flags=0,type=0,kind=0; std::string val; };
struct Slot { u8 type=0; std::string nh; };
struct PEntry { std::vector<Comp> comps; std::vector<Slot> slots; };

static bool parse_attrs(const u8* ab,size_t al,const u8* pfx_with_len,size_t plen_bytes,PEntry& pe){
    pe.comps.clear(); pe.slots.clear();
    size_t q=0;
    while(q<al){
        if(q+2>al) return false;
        u8 flags=ab[q], type=ab[q+1]; q+=2;
        size_t l;
        if(flags&0x10){ if(q+2>al) return false; l=be16(ab+q); q+=2; }
        else { if(q>=al) return false; l=ab[q++]; }
        if(q+l>al) return false;
        const u8* v=ab+q; q+=l;
        if(type==3){
            pe.comps.push_back(Comp{flags,type,1,std::string()});
            pe.slots.push_back(Slot{type,std::string((const char*)v,l)});
        } else if(type==14 && l>=5){
            u8 nhl=v[3];
            if(size_t(4+nhl+1)<=l){
                const u8* nlri=v+4+nhl+1; size_t nlen=l-(4+nhl+1);
                if(nlen==plen_bytes && memcmp(nlri,pfx_with_len,nlen)==0){
                    std::string cv; cv.append((const char*)v,4); cv.push_back(char(v[4+nhl]));
                    pe.comps.push_back(Comp{flags,type,1,std::move(cv)});
                    pe.slots.push_back(Slot{type,std::string((const char*)v+4,nhl)});
                } else pe.comps.push_back(Comp{flags,type,0,std::string((const char*)v,l)});
            } else pe.comps.push_back(Comp{flags,type,0,std::string((const char*)v,l)});
        } else pe.comps.push_back(Comp{flags,type,0,std::string((const char*)v,l)});
    }
    return true;
}

static void profile_key(const PEntry& pe,std::string& k){
    k.clear();
    Buf b; b.var(pe.comps.size());
    for(const auto& c: pe.comps){
        b.u8v(c.flags); b.u8v(c.type); b.u8v(c.kind);
        if(c.val.size()>65535) { /* impossible for BGP attr, guarded by caller */ }
        b.u16le(u16(c.val.size()));
        b.bytes(c.val.data(),c.val.size());
    }
    k.assign((const char*)b.d.data(),b.d.size());
}

struct RRec { u32 ts=0; u16 typ=0,sub=0; const u8* body=nullptr; u32 blen=0; };
struct ParsedRec {
    bool structural=false; u32 seq=0; u8 plen=0; std::string prefix; std::vector<u16> cnts;
    std::vector<u32> peers; std::vector<u32> times; std::vector<PEntry> entries;
};

static bool parse_rib_record(const RRec& r,ParsedRec& out){
    out=ParsedRec(); out.structural=true;
    const u8* body=r.body; u32 ln=r.blen;
    if(ln<7) return false;
    size_t p=0; out.seq=be32(body); p=4;
    out.plen=body[p++];
    if((r.sub==2 && out.plen>32) || (r.sub==4 && out.plen>128)) return false;
    size_t nb=(out.plen+7)/8;
    if(p+nb+2>ln) return false;
    out.prefix.assign((const char*)body+p,nb); p+=nb;
    u16 cnt=be16(body+p); p+=2;
    out.cnts.resize(cnt);
    u8 pbuf[17]; pbuf[0]=out.plen; if(nb) memcpy(pbuf+1,body+5,nb);
    out.entries.resize(cnt); out.peers.resize(cnt); out.times.resize(cnt);
    for(u16 i=0;i<cnt;i++){
        if(p+8>ln) return false;
        u16 peer=be16(body+p); u32 ot=be32(body+p+2); u16 al=be16(body+p+6); p+=8;
        if(p+al>ln) return false;
        out.peers[i]=peer; out.times[i]=ot;
        if(!parse_attrs(body+p,al,pbuf,nb+1,out.entries[i])) return false;
        p+=al;
    }
    return p==ln;
}

// ---------- file helpers ----------
static bool read_file(const char* fn,std::vector<u8>& d){
    FILE* f=fopen(fn,"rb"); if(!f){ perror(fn); return false; }
    if(fseek(f,0,SEEK_END)!=0){ fclose(f); return false; }
    long n=ftell(f); if(n<0){ fclose(f); return false; }
    if(fseek(f,0,SEEK_SET)!=0){ fclose(f); return false; }
    d.resize(size_t(n));
    if(n && fread(d.data(),1,size_t(n),f)!=size_t(n)){ fprintf(stderr,"short read: %s\n",fn); fclose(f); return false; }
    fclose(f); return true;
}
static bool write_file(const char* fn,const std::vector<u8>& d){
    FILE* f=fopen(fn,"wb"); if(!f){ perror(fn); return false; }
    if(!d.empty() && fwrite(d.data(),1,d.size(),f)!=d.size()){ perror("write"); fclose(f); return false; }
    if(fclose(f)!=0){ perror("close"); return false; }
    return true;
}
static bool xz_encode(const std::vector<u8>& in,std::vector<u8>& out){
    if(in.empty()){ out.clear(); return true; }
    size_t bound=lzma_stream_buffer_bound(in.size());
    out.resize(bound);
    size_t op=0;
    lzma_ret r=lzma_easy_buffer_encode(9|LZMA_PRESET_EXTREME,LZMA_CHECK_CRC64,nullptr,in.data(),in.size(),out.data(),&op,out.size());
    if(r!=LZMA_OK){ fprintf(stderr,"lzma encode failed: %d\n",int(r)); return false; }
    out.resize(op); return true;
}
static bool xz_decode(const u8* in,size_t csize,size_t usize,std::vector<u8>& out){
    out.resize(usize);
    uint64_t memlimit=UINT64_MAX; size_t ip=0,op=0;
    lzma_ret r=lzma_stream_buffer_decode(&memlimit,0,nullptr,in,&ip,csize,out.data(),&op,usize);
    if(r!=LZMA_OK || ip!=csize || op!=usize){ fprintf(stderr,"lzma decode failed: %d (in %zu/%zu out %zu/%zu)\n",int(r),ip,csize,op,usize); return false; }
    return true;
}

// ---------- encoder ----------
static bool encode_file(const char* inpath,const char* outpath){
    std::vector<u8> in;
    if(!read_file(inpath,in)) return false;
    Buf st[NSTREAMS];
    u8 digest[32]; sha256_buf(in.data(),in.size(),digest);

    std::unordered_map<std::string,u32> pmap; pmap.reserve(1<<20);
    std::vector<std::string> profiles; profiles.reserve(1<<20);
    std::map<u32,std::map<std::string,u64>> nhcounts;
    u64 nrec=0,nent=0,nslt=0,nraw=0;

    // ---- pass 1: parse, validate, profile dictionary, meta/entry streams ----
    size_t off=0;
    bool first_ts=true,first_seq=true; u32 prev_ts=0,prev_seq=0;
    std::string key;
    while(off+12<=in.size()){
        RRec r; r.ts=be32(&in[off]); r.typ=be16(&in[off+4]); r.sub=be16(&in[off+6]); r.blen=be32(&in[off+8]);
        if(u64(off)+12+u64(r.blen)>in.size()){ fprintf(stderr,"truncated MRT record at %zu\n",off); return false; }
        r.body=&in[off+12]; off+=12+r.blen; nrec++;
        bool structural=(r.typ==13 && (r.sub==2 || r.sub==4));
        ParsedRec pr; bool ok=false;
        if(structural) ok=parse_rib_record(r,pr);
        // timestamp delta (shared by structural and raw records)
        auto emit_ts = [&](){
            if(first_ts){ st[S_META].var(r.ts); first_ts=false; }
            else st[S_META].zz(int64_t(r.ts)-int64_t(prev_ts));
            prev_ts=r.ts;
        };
        if(structural && ok){
            Buf& m=st[S_META]; m.u8v(r.sub==2?0:1); emit_ts();
            if(first_seq){ m.var(pr.seq); first_seq=false; }
            else m.zz(int64_t(pr.seq)-int64_t(prev_seq));
            prev_seq=pr.seq;
            m.u8v(pr.plen); m.bytes(pr.prefix.data(),pr.prefix.size()); m.var(pr.cnts.size());
            for(size_t i=0;i<pr.entries.size();i++){
                PEntry& e=pr.entries[i];
                profile_key(e,key);
                auto it=pmap.find(key);
                u32 id;
                if(it==pmap.end()){
                    id=u32(profiles.size());
                    profiles.push_back(key);
                    pmap.emplace(key,id);
                } else id=it->second;
                st[S_PIDS].var(id);
                st[S_PEERS].var(pr.peers[i]);
                st[S_TIMES].u32le(pr.times[i]);
                for(const auto& sl: e.slots){
                    u32 k=(pr.peers[i]<<8)|sl.type;
                    nhcounts[k][sl.nh]++;
                    nslt++;
                }
                nent++;
            }
        } else {
            Buf& m=st[S_META]; m.u8v(2); emit_ts(); m.var(r.typ); m.var(r.sub); m.var(r.blen);
            st[S_RAW].bytes(r.body,r.blen);
            nraw++;
        }
    }
    if(off!=in.size()){ fprintf(stderr,"trailing %zu bytes after MRT records\n",in.size()-off); return false; }
    { Buf b; b.var(nrec); b.bytes(st[S_META].d.data(),st[S_META].d.size()); st[S_META].d.swap(b.d); }

    // profile table in first-occurrence order
    st[S_PROFILES].var(profiles.size());
    for(const auto& p: profiles) st[S_PROFILES].bytes(p.data(),p.size());

    // deterministic default next hop per (peer,type): highest count, then lexicographically smallest
    std::map<u32,std::string> defaults;
    for(auto& kv: nhcounts){
        u64 best=0; std::string bestv; bool have=false;
        for(auto& x: kv.second){
            if(!have || x.second>best || (x.second==best && x.first<bestv)){ best=x.second; bestv=x.first; have=true; }
        }
        defaults[kv.first]=bestv;
        st[S_NHDEF].var(kv.first); st[S_NHDEF].var(bestv.size()); st[S_NHDEF].bytes(bestv.data(),bestv.size());
    }
    {
        Buf b; b.var(defaults.size()); b.bytes(st[S_NHDEF].d.data(),st[S_NHDEF].d.size());
        st[S_NHDEF].d.swap(b.d);
    }

    // ---- pass 2: next-hop references (only exceptions are kept explicitly) ----
    std::map<std::pair<u32,std::string>,u32> exmap;
    std::vector<std::pair<u32,std::string>> exceptions;
    off=0;
    while(off+12<=in.size()){
        RRec r; r.ts=be32(&in[off]); r.typ=be16(&in[off+4]); r.sub=be16(&in[off+6]); r.blen=be32(&in[off+8]);
        r.body=&in[off+12]; off+=12+r.blen;
        if(!(r.typ==13 && (r.sub==2 || r.sub==4))) continue;
        ParsedRec pr; bool ok=parse_rib_record(r,pr);
        if(!ok) continue; // was stored raw in pass 1
        for(size_t i=0;i<pr.entries.size();i++){
            u32 peer=pr.peers[i];
            for(const auto& sl: pr.entries[i].slots){
                u32 k=(peer<<8)|sl.type;
                auto dit=defaults.find(k);
                if(dit==defaults.end()){ fprintf(stderr,"internal: missing default\n"); return false; }
                if(sl.nh==dit->second){ st[S_NHREF].var(0); }
                else {
                    auto pk=std::make_pair(k,sl.nh);
                    auto eit=exmap.find(pk);
                    u32 id;
                    if(eit==exmap.end()){ id=u32(exceptions.size()); exmap.emplace(pk,id); exceptions.push_back(pk); }
                    else id=eit->second;
                    st[S_NHREF].var(u64(id)+1);
                }
            }
        }
    }
    st[S_NHEXC].var(exceptions.size());
    for(const auto& ex: exceptions){
        st[S_NHEXC].var(ex.first); st[S_NHEXC].var(ex.second.size()); st[S_NHEXC].bytes(ex.second.data(),ex.second.size());
    }

    // ---- compression ----
    struct Rec { u64 usize=0,csize=0; u8 method=0; std::vector<u8> data; };
    std::vector<Rec> recs(NSTREAMS);
    for(int i=0;i<NSTREAMS;i++){
        recs[i].usize=st[i].d.size();
        if(st[i].d.empty()){ recs[i].method=0; recs[i].csize=0; recs[i].data.clear(); continue; }
        std::vector<u8> z;
        if(!xz_encode(st[i].d,z)) return false;
        if(z.size()<st[i].d.size()){ recs[i].method=1; recs[i].csize=z.size(); recs[i].data.swap(z); }
        else { recs[i].method=0; recs[i].csize=st[i].d.size(); recs[i].data=st[i].d; }
    }
    size_t total=HDR_SIZE;
    for(int i=0;i<NSTREAMS;i++){ if(total>SIZE_MAX-recs[i].csize){fprintf(stderr,"size overflow\n");return false;} total+=recs[i].csize; }
    std::vector<u8> out(total,0);
    memcpy(out.data(),MAGIC,8); out[8]=VERSION; out[9]=NSTREAMS; out[10]=0; out[11]=0;
    put_u64le(out.data()+12,in.size()); memcpy(out.data()+20,digest,32);
    size_t p=HDR_SIZE;
    for(int i=0;i<NSTREAMS;i++){
        u8* h=out.data()+52+size_t(i)*24;
        put_u64le(h,recs[i].usize); put_u64le(h+8,recs[i].csize); h[16]=recs[i].method;
        if(recs[i].csize) memcpy(out.data()+p,recs[i].data.data(),recs[i].csize);
        p+=recs[i].csize;
    }
    if(!write_file(outpath,out)) return false;
    fprintf(stderr,"bgpz encode: raw=%zu bytes records=%llu entries=%llu slots=%llu profiles=%zu raw_records=%llu archive=%zu bytes ratio=%.3f\n",
        in.size(),(unsigned long long)nrec,(unsigned long long)nent,(unsigned long long)nslt,profiles.size(),(unsigned long long)nraw,total,
        total?double(in.size())/double(total):0.0);
    for(int i=0;i<NSTREAMS;i++) fprintf(stderr,"  stream %-13s usize=%10llu csize=%10llu method=%u\n",SNAME[i],(unsigned long long)recs[i].usize,(unsigned long long)recs[i].csize,unsigned(recs[i].method));
    return true;
}

// ---------- decoder ----------
static bool append_attr(Buf& b,u8 flags,u8 type,const u8* v,size_t len){
    b.u8v(flags); b.u8v(type);
    if(flags&0x10){ if(len>65535) return false; b.u8v(u8(len>>8)); b.u8v(u8(len)); }
    else { if(len>255) return false; b.u8v(u8(len)); }
    if(len) b.bytes(v,len);
    return true;
}
static bool emit_bytes(FILE* f,Sha256& sha,const u8* p,size_t n){ if(n && fwrite(p,1,n,f)!=n) return false; sha.update(p,n); return true; }

static bool decode_file(const char* inpath,const char* outpath){
    std::vector<u8> arc; if(!read_file(inpath,arc)) return false;
    if(arc.size()<HDR_SIZE || memcmp(arc.data(),MAGIC,8)!=0 || arc[8]!=VERSION || arc[9]!=NSTREAMS){ fprintf(stderr,"bad bgpz header\n"); return false; }
    u64 raw_size=get_u64le(arc.data()+12); u8 digest[32]; memcpy(digest,arc.data()+20,32);
    std::vector<u8> sd[NSTREAMS];
    size_t p=HDR_SIZE;
    for(int i=0;i<NSTREAMS;i++){
        const u8* h=arc.data()+52+size_t(i)*24;
        u64 usize=get_u64le(h),csize=get_u64le(h+8); u8 method=h[16];
        if(csize>arc.size()-p || usize>(4ULL<<30)){ fprintf(stderr,"bad stream sizes\n"); return false; }
        if(method==0){ if(csize!=usize){ fprintf(stderr,"raw stream size mismatch\n"); return false; } sd[i].assign(arc.begin()+p,arc.begin()+p+csize); }
        else if(method==1){ if(!xz_decode(arc.data()+p,csize,usize,sd[i])) return false; }
        else { fprintf(stderr,"unknown stream method %u\n",method); return false; }
        p+=csize;
    }
    if(p!=arc.size()){ fprintf(stderr,"trailing archive bytes\n"); return false; }

    // profiles: offsets into uncompressd block
    Reader pr(sd[S_PROFILES].data(),sd[S_PROFILES].size());
    u64 N=pr.var();
    if(!pr.ok || N>sd[S_PROFILES].size()+1){ fprintf(stderr,"bad profile count\n"); return false; }
    std::vector<size_t> poff(N);
    for(u64 i=0;i<N;i++){
        poff[i]=pr.pos; u64 nc=pr.var(); if(!pr.ok || nc>4096){ fprintf(stderr,"bad profile\n"); return false; }
        for(u64 j=0;j<nc;j++){
            pr.u8v(); pr.u8v(); pr.u8v(); u16 l=pr.u16le(); pr.take(l);
            if(!pr.ok){ fprintf(stderr,"truncated profile\n"); return false; }
        }
    }
    if(!pr.done()){ fprintf(stderr,"trailing profile bytes\n"); return false; }

    std::map<u32,std::string> defaults;
    {
        Reader r(sd[S_NHDEF].data(),sd[S_NHDEF].size()); u64 n=r.var();
        if(!r.ok) return false;
        for(u64 i=0;i<n;i++){ u64 k=r.var(); u64 l=r.var(); const u8* v=r.take(l); if(!r.ok || k>0xffffffffULL || l>65535){ fprintf(stderr,"bad nh defaults\n"); return false; } defaults[u32(k)].assign((const char*)v,l); }
        if(!r.done()){ fprintf(stderr,"trailing nh defaults\n"); return false; }
    }
    struct Ex { u32 key; std::string nh; };
    std::vector<Ex> exceptions;
    {
        Reader r(sd[S_NHEXC].data(),sd[S_NHEXC].size()); u64 n=r.var();
        if(!r.ok || n>sd[S_NHEXC].size()+1){ fprintf(stderr,"bad nh exception count\n"); return false; } exceptions.reserve(size_t(n));
        for(u64 i=0;i<n;i++){ u64 k=r.var(); u64 l=r.var(); const u8* v=r.take(l); if(!r.ok || k>0xffffffffULL || l>65535){ fprintf(stderr,"bad nh exceptions\n"); return false; } exceptions.push_back(Ex{u32(k),std::string((const char*)v,l)}); }
        if(!r.done()){ fprintf(stderr,"trailing nh exceptions\n"); return false; }
    }

    Reader mr(sd[S_META].data(),sd[S_META].size());
    Reader rr(sd[S_RAW].data(),sd[S_RAW].size());
    Reader pe(sd[S_PEERS].data(),sd[S_PEERS].size());
    Reader tr(sd[S_TIMES].data(),sd[S_TIMES].size());
    Reader pir(sd[S_PIDS].data(),sd[S_PIDS].size());
    Reader nr(sd[S_NHREF].data(),sd[S_NHREF].size());
    u64 nrec=mr.var(); if(!mr.ok){ fprintf(stderr,"bad meta\n"); return false; }

    const u8* profbase=sd[S_PROFILES].data(); size_t profsize=sd[S_PROFILES].size();
    FILE* out=fopen(outpath,"wb"); if(!out){ perror(outpath); return false; }
    Sha256 sha; u64 written=0;
    bool first_ts=true,first_seq=true; u32 prev_ts=0,prev_seq=0;
    bool ok=true;
    auto die=[&](const char* msg){ if(ok){ fprintf(stderr,"decode error: %s\n",msg); ok=false; } };
    for(u64 ri=0;ri<nrec && ok;ri++){
        u8 kind=mr.u8v(); if(!mr.ok){ die("meta kind"); break; }
        u32 ts;
        if(first_ts){ u64 tv=mr.var(); if(!mr.ok||tv>0xffffffffULL){die("timestamp");break;} ts=u32(tv); first_ts=false; }
        else { int64_t d=mr.zz(); if(!mr.ok){die("timestamp delta");break;} ts=u32(int64_t(prev_ts)+d); }
        prev_ts=ts;
        Buf body;
        u16 typ=0,sub=0;
        if(kind==0 || kind==1){
            u32 seq;
            if(first_seq){ u64 sv=mr.var(); if(!mr.ok||sv>0xffffffffULL){die("seq");break;} seq=u32(sv); first_seq=false; }
            else { int64_t d=mr.zz(); if(!mr.ok){die("seq delta");break;} seq=u32(int64_t(prev_seq)+d); }
            prev_seq=seq;
            u8 plen=mr.u8v(); size_t nb=(plen+7)/8; const u8* pfx=mr.take(nb); u64 cnt=mr.var();
            if(!mr.ok || cnt>65535){ die("rib prefix/count"); break; }
            typ=13; sub=(kind==0)?2:4;
            u8 hb[8]; put_u32be(hb,seq); body.bytes(hb,4); body.u8v(plen); if(nb) body.bytes(pfx,nb); body.u8v(u8(cnt>>8)); body.u8v(u8(cnt));
            for(u64 ei=0;ei<cnt && ok;ei++){
                u64 peer=pe.var(); u32 ot=tr.u32le(); u64 pid=pir.var();
                if(!pe.ok||!tr.ok||!pir.ok){ die("entry streams"); break; }
                if(peer>65535 || pid>=N){ die("entry range"); break; }
                Reader x(profbase+poff[pid],profsize-poff[pid]);
                u64 nc=x.var();
                Buf attrs;
                for(u64 ci=0;ci<nc && ok;ci++){
                    u8 flags=x.u8v(), atype=x.u8v(), ckind=x.u8v(); u16 l=x.u16le(); const u8* val=x.take(l);
                    if(!x.ok){ die("profile parse"); break; }
                    if(ckind==0){
                        if(!append_attr(attrs,flags,atype,val,l)){ die("attribute length"); break; }
                    } else if(ckind==1){
                        u64 ref=nr.var(); if(!nr.ok){ die("nh ref"); break; }
                        u32 key=(u32(peer)<<8)|atype; std::string nh;
                        if(ref==0){ auto it=defaults.find(key); if(it==defaults.end()){ die("missing nh default"); break; } nh=it->second; }
                        else { u64 id=ref-1; if(id>=exceptions.size() || exceptions[id].key!=key){ die("bad nh exception"); break; } nh=exceptions[id].nh; }
                        if(atype==3){
                            if(!append_attr(attrs,flags,atype,(const u8*)nh.data(),nh.size())){ die("nh attr"); break; }
                        } else if(atype==14){
                            if(l!=5){ die("mp reach template"); break; }
                            std::string v2; v2.append((const char*)val,4); v2.append(nh); v2.push_back(char(val[4]));
                            v2.push_back(char(plen)); if(nb) v2.append((const char*)pfx,nb);
                            if(!append_attr(attrs,flags,atype,(const u8*)v2.data(),v2.size())){ die("mp reach attr"); break; }
                        } else { die("bad slot type"); break; }
                    } else { die("bad component kind"); break; }
                }
                if(!ok) break;
                if(attrs.d.size()>65535){ die("attrs too large"); break; }
                u8 eh[8]; put_u16be(eh,u16(peer)); put_u32be(eh+2,ot); put_u16be(eh+6,u16(attrs.d.size())); body.bytes(eh,8);
                if(!attrs.d.empty()) body.bytes(attrs.d.data(),attrs.d.size());
            }
        } else if(kind==2){
            u64 tv=mr.var(), sv=mr.var(), lv=mr.var();
            if(!mr.ok || tv>65535 || sv>65535 || lv>0xffffffffULL){ die("raw meta"); break; }
            typ=u16(tv); sub=u16(sv); const u8* rb=rr.take(size_t(lv)); if(!rr.ok){ die("raw body"); break; }
            if(lv) body.bytes(rb,size_t(lv));
        } else { die("unknown record kind"); break; }
        if(!ok) break;
        u8 hdr[12]; put_u32be(hdr,ts); put_u16be(hdr+4,typ); put_u16be(hdr+6,sub); put_u32be(hdr+8,u32(body.d.size()));
        if(!emit_bytes(out,sha,hdr,12) || (!body.d.empty() && !emit_bytes(out,sha,body.d.data(),body.d.size()))){ die("write failed"); break; }
        written += 12 + body.d.size();
    }
    if(ok && !(mr.done() && pe.done() && tr.done() && pir.done() && nr.done() && rr.done())) die("unconsumed stream bytes");
    if(fclose(out)!=0){ perror("close"); ok=false; }
    if(ok){
        u8 got[32]; sha.finish(got);
        if(written!=raw_size || memcmp(got,digest,32)!=0){ fprintf(stderr,"integrity mismatch (size %llu vs %llu)\n",(unsigned long long)written,(unsigned long long)raw_size); ok=false; }
    }
    if(!ok){ if(!getenv("BGPZ_KEEP")) remove(outpath); return false; }
    fprintf(stderr,"bgpz decode: records=%llu output=%llu bytes sha256=ok\n",(unsigned long long)nrec,(unsigned long long)written);
    return true;
}

static void usage(const char* a){ fprintf(stderr,"usage: %s c|d input output\n       %s i archive.bgpz\n",a,a); }
static int info_file(const char* path){
    std::vector<u8> arc; if(!read_file(path,arc)) return 1;
    if(arc.size()<HDR_SIZE || memcmp(arc.data(),MAGIC,8)!=0){ fprintf(stderr,"not a bgpz archive\n"); return 1; }
    printf("bgpz version=%u raw_size=%llu archive_size=%zu\n",unsigned(arc[8]),(unsigned long long)get_u64le(arc.data()+12),arc.size());
    for(int i=0;i<NSTREAMS;i++){ const u8* h=arc.data()+52+size_t(i)*24; printf("  %-13s uncompressed=%10llu compressed=%10llu method=%u\n",SNAME[i],(unsigned long long)get_u64le(h),(unsigned long long)get_u64le(h+8),unsigned(h[16])); }
    return 0;
}
int main(int argc,char** argv){
    if(argc<2){ usage(argv[0]); return 2; }
    if(std::string(argv[1])=="c"){
        if(argc!=4){ usage(argv[0]); return 2; }
        return encode_file(argv[2],argv[3])?0:1;
    } else if(std::string(argv[1])=="d"){
        if(argc!=4){ usage(argv[0]); return 2; }
        return decode_file(argv[2],argv[3])?0:1;
    } else if(std::string(argv[1])=="i"){
        if(argc!=3){ usage(argv[0]); return 2; }
        return info_file(argv[2]);
    }
    usage(argv[0]); return 2;
}
