(() => {
"use strict";
const $ = id => document.getElementById(id);
const trip = JSON.parse($("trip").textContent);
const source = document.documentElement.cloneNode(true);
const stops = trip.stops;
const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
const modes = [["步行", 1], ["快走", 1.55], ["骑行", 2.35], ["观光车", 3.2]];
const visited = new Set(trip.visited || []);
let position = 0, current = -1, selected = 0, speed = 0, indoor = false;
let direction = 0, touring = false, breakUntil = 0, flying = false, guideLine = 0;
let last = performance.now(), toastTimer, legs = [], points = [], pinned = false;
let hold, downAt, editing = false;
const active = () => stops[current];
const countPhotos = () => stops.reduce((n, s) => n + s.photos.length, 0);
const key = () => "travel-memory-game:" + trip.id;
try {
  const saved = JSON.parse(localStorage.getItem(key()));
  for (const id of saved?.visited || []) visited.add(id);
} catch {}
function remember() {
  try { localStorage.setItem(key(), JSON.stringify({visited: [...visited]})); } catch {}
}
function el(tag, text, cls) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (cls) element.className = cls;
  return element;
}
function button(text, fn, cls) {
  const b = el("button", text, cls);
  b.type = "button";
  b.onclick = fn;
  return b;
}
function toast(text) {
  $("toast").hidden = false;
  $("toast").textContent = text;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, 2800);
}
function openSheet(title, viewer = false) {
  stop();
  $("sheet").classList.toggle("viewer", viewer);
  $("heading").textContent = title;
  $("content").replaceChildren();
  if (!$("sheet").open) $("sheet").showModal();
  $("sheet").scrollTop = 0;
  return $("content");
}
function close() { $("sheet").close(); }
$("close").onclick = close;
$("sheet").onclick = e => {
  if (e.target === $("sheet")) {
    const r = $("sheet").getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) close();
  }
};
const hasCoords = s => Number.isFinite(s?.lat) && Number.isFinite(s?.lon);
const loc = s => hasCoords(s) && s.confidence !== "unknown";
const confidence = s => !loc(s) ? "位置待确认" : s.confidence === "confirmed" ? "已定位" : "大致位置";
const route = s => s?.approach?.length >= 2;
function surface(canvas) {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  const ratio = Math.min(2, devicePixelRatio || 1);
  if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(h * ratio)) {
    canvas.width = Math.round(w * ratio); canvas.height = Math.round(h * ratio);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, w, h);
  return [ctx, w, h];
}
// An original vector landscape for stops without photographs.
function landscape(index) {
  const [c,w,h] = surface($("land"));
  const tones = [["#87c8cb","#ffe4b4","#ec975b"],["#79a0b4","#fbd4b3","#ed7652"],["#62658e","#f6ad90","#f45639"]][index % 3];
  function gradient(y1,y2,...colors) {
    const g = c.createLinearGradient(0,y1,0,y2);
    colors.forEach((col,i) => g.addColorStop(i/(colors.length-1),col));
    return g;
  }
  function poly(verts,col) {
    c.fillStyle=col; c.beginPath();
    for (const [x,y] of verts) c.lineTo(x,y);
    c.closePath(); c.fill();
  }
  let seed=133+index;
  function rnd() { seed = (seed*16807)%2147483647; return seed/2147483647; }
  c.fillStyle=gradient(0,h*.63,tones[0],tones[1]); c.fillRect(0,0,w,h);
  const sun=w*(.67-index%3*.14), u=Math.min(w,h);
  c.fillStyle="#fff2c4"; c.beginPath(); c.arc(sun,h*.31,u*.088,0,Math.PI*2); c.fill();
  for(let i=0;i<5;i++) {
    const x=w*(.22+rnd()*.29),y=h*(.18+rnd()*.13);
    c.strokeStyle="#354955"; c.lineWidth=1.6;
    c.beginPath(); c.moveTo(x-8,y-3); c.quadraticCurveTo(x-2,y-3,x,y+1); c.quadraticCurveTo(x+2,y-3,x+8,y-4); c.stroke();
  }
  for(let j=0;j<3;j++) {
    const line=[[0,h]];
    for(let i=0;i<=80;i++) line.push([i*w/80,h*(.405+j*.064+.064*Math.sin(i*.09+j*4+index)+.024*Math.cos(i*.2+j)) + rnd()*4]);
    poly([...line,[w,h]],["#849e9d","#577f84","#38666c"][j]);
  }
  c.fillStyle=gradient(h*.55,h,"#94c6bc","#286277"); c.fillRect(0,h*.55,w,h*.45);
  for(let i=0;i<320;i++) {
    c.fillStyle=i%3?"#e2fff627":"#fff4c470";
    c.fillRect(i%3?rnd()*w:sun+(rnd()-.5)*u*.23,h*(.55+.42*rnd()),rnd()*u*.06,1.6);
  }
  const shore = index%2 ? .48 : .39;
  poly([[0,h*.45],[shore*w,h*.57],[w*.23,h*.62],[0,h*.65]],"#284f54");
  for(let i=0;i<15;i++){
    const a=u*(.035+.038*rnd()),x=shore*w*(1-i/14)-a,y=h*(.56+rnd()*.043)-a*.85;
    c.fillStyle=["#f3d3a9","#e7a771","#f1ebe0"][i%3]; c.fillRect(x,y,a,a*.85);
    poly([[x-a*.08,y],[x+a*.28,y-a*.48],[x+a*.78,y-a*.48],[x+a*1.05,y]],"#873e35");
    for(let j=1;j<=3;j++){c.fillStyle="#425155";c.fillRect(x+a*j/4,y+a*.15,a*.1,a*.2);}
  }
  const x=w*(.78-index%3*.085),y=h*.54,b=u*.084;
  poly([[x-b*1.8,y+b*.5],[x-b,y-b*.25],[x,y-b*.5],[x+b*1.6,y+b*.4]],"#24464e");
  poly([[x-b*.39,y],[x-b*.25,y-b*2.25],[x+b*.25,y-b*2.25],[x+b*.39,y]],"#fff1d4");
  for(const k of [.55,1.5]) c.fillStyle=tones[2],c.fillRect(x-.34*b,y-b*k,.68*b,b*.32);
  c.fillStyle="#213f49"; c.fillRect(x-b*.38,y-b*2.57,b*.76,b*.45);
  c.fillStyle="#ffeaa5"; c.fillRect(x-b*.23,y-b*2.52,b*.46,b*.32);
  poly([[x-b*.52,y-b*2.57],[x,y-b*3.04],[x+b*.52,y-b*2.57]],"#a24335");
  poly([[0,h],[0,.67*h],[.26*w,h*.73],[.51*w,h]],"#163d42");
  const bx=w*.52, by=h*.64;
  poly([[bx,by],[bx+b*.92,by],[bx+b*.75,by+b*.18],[bx+b*.12,by+b*.18]],"#5a362f");
  poly([[bx+b*.48,by-b*.91],[bx+b*.48,by-b*.05],[bx+b*.02,by-b*.05]],"#fff0c8");
  poly([[bx+b*.54,by-b*.75],[bx+b*.54,by-b*.05],[bx+b*.9,by-b*.05]],tones[2]);
}
function plan() {
  const origin=stops.find(loc);
  pinned = !!origin;
  const lat0 = origin?.lat || 0, lon0 = origin?.lon || 0;
  const project = ([lat,lon]) => [((lon-lon0+540)%360-180)*Math.cos(lat0*Math.PI/180)*111195,(lat0-lat)*111195];
  points = stops.map((s,i) => loc(s) ? project([s.lat,s.lon]) : [i*100, Math.cos(i*2.4)*30]);
  const unknown=stops.filter(s=>!loc(s)).length;
  if(pinned && unknown) {
    const known=points.filter((p,i)=>loc(stops[i]));
    const x=known.map(p=>p[0]),y=known.map(p=>p[1]);
    const span=Math.max(100,Math.max(...x)-Math.min(...x),Math.max(...y)-Math.min(...y));
    const left=Math.min(...x),bottom=Math.max(...y)+span*.52;
    let n=0;
    points.forEach((p,i)=>{
      if(!loc(stops[i])) points[i]=[left+span*((++n)/(unknown+1)),bottom];
    });
  }
  legs = stops.slice(1).map((s,i) => {
    const real = loc(s) && loc(stops[i]) && route(s);
    const path = real ? s.approach.map(project) : [points[i],points[i+1]];
    const cumulative = [0];
    for (let j=1;j<path.length;j++) cumulative.push(cumulative[j-1]+Math.hypot(path[j][0]-path[j-1][0],path[j][1]-path[j-1][1]));
    const length = cumulative.at(-1);
    return {real,path,cumulative,length,seconds:real ? Math.min(40,Math.max(4,length/4.9)) : 6};
  });
  $("mapKind").textContent = pinned ? (legs.some(l=>l.real) ? "路线图 · 北 ↑" : "地点 · 北 ↑") : "旅程示意图";
}
function drawMap(canvas) {
  const [c,w,h] = surface(canvas);
  if(!w || !h || !points.length) return;
  const full = canvas.id === "largeMap", pad=full?21:13;
  let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity;
  function bound([x,y]) {minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y);}
  points.forEach(bound);
  for(const l of legs) l.path.forEach(bound);
  const scale=Math.min((w-2*pad)/Math.max(maxX-minX,.01),(h-2*pad)/Math.max(maxY-minY,.01));
  const xy=([x,y])=>[w/2+(x-(minX+maxX)/2)*scale,h/2+(y-(minY+maxY)/2)*scale];
  for(const l of legs){
    c.beginPath(); c.setLineDash(l.real?[]:[4,4]); c.strokeStyle=l.real?"#92ddc3":"#abc3c0"; c.lineWidth=full?3:2;
    for(const p of l.path) c.lineTo(...xy(p));
    c.stroke();
  }
  c.setLineDash([]);
  points.forEach((p,i)=>{
    const [x,y]=xy(p);
    c.beginPath();c.arc(x,y,full?11:4,0,Math.PI*2);
    c.fillStyle=pinned&&!loc(stops[i])?"#edb3a5":visited.has(stops[i].id)?"#ffdc95":"#bbd4cb"; c.fill();
    if(full){c.fillStyle="#173739"; c.font="bold 12px system-ui"; c.textAlign="center";c.fillText(pinned&&!loc(stops[i])?"?":i+1,x,y+4);}
  });
  const i=Math.floor(position), f=position-i;
  let dot=points[i];
  if(f && legs[i]) {
    const {path,cumulative,length}=legs[i];
    const d=length*f;
    let j=1;
    while(j<path.length-1 && cumulative[j]<d) j++;
    const r=(d-cumulative[j-1])/(cumulative[j]-cumulative[j-1]||1);
    dot=path[j].map((v,k)=>path[j-1][k]*(1-r)+v*r);
  }
  if(dot){
    c.beginPath(); c.arc(...xy(dot),full?15:6,0,Math.PI*2);
    c.strokeStyle="#fffaf0"; c.lineWidth=2; c.stroke();
    if(!full||f){c.fillStyle="#f47c50";c.fill();}
  }
  if(full) canvas.onclick=e=>{
    const rect=canvas.getBoundingClientRect();
    const d=points.map(p=>{const [x,y]=xy(p);return Math.hypot(x-e.clientX+rect.left,y-e.clientY+rect.top);});
    const nearest=Math.min(...d);
    if(nearest<26) fly(d.indexOf(nearest));
  };
}
function progress() {
  const pct = position / Math.max(1,stops.length-1) * 100 + "%";
  $("fill").style.width = $("traveler").style.left = pct;
  $("traveler").classList.toggle("moving",!!direction && performance.now()>=breakUntil);
  $("traveler").firstElementChild.style.transform = direction<0?"scaleX(-1)":"";
  $("auto").textContent = direction ? "暂停行程" : "自动游览";
  drawMap($("smallMap"));
}
function showPhoto() {
  const s=active(), ph=s?.photos[selected];
  const hasPhoto=!!ph;
  $("photo").hidden=$("blur").hidden=!hasPhoto;
  if(hasPhoto) {
    $("photo").src = $("blur").src = ph.src;
  } else {
    $("photo").removeAttribute("src"); $("blur").removeAttribute("src");
    landscape(Math.max(0,current));
  }
  const notes = [s?.note,ph?.caption].filter(Boolean);
  $("note").textContent = notes.join(" · ") || (s ? (hasPhoto?"点开照片，重温这一刻。":"在这里加一张当时的照片。"):"点「＋ 照片」，从旅行的第一站开始。");
  $("day").textContent = s ? [s.day,indoor?"室内":(hasPhoto ? confidence(s) : "示意插画"),s.photos.length>1?(selected+1)+" / "+s.photos.length:""].filter(Boolean).join("   ·   ") : "旅程起点";
  $("zoom").hidden=!hasPhoto;
  $("zoom").textContent=hasPhoto&&s.photos.length>1?"照片 × "+s.photos.length:"放大照片";
  $("inside").hidden=!s?.photos.some(p=>p.kind==="inside") || !s?.photos.some(p=>p.kind!=="inside");
  $("inside").textContent=indoor?"回到街上":"进入室内";
  $("talk").hidden=!s?.dialogue?.length;
}
function arrive(index, announce = true) {
  current=index;
  position=Math.max(0,index);
  const s=active();
  indoor=false; guideLine=0;
  if(s){
    visited.add(s.id); remember();
    selected=Math.max(0,s.photos.findIndex(p=>p.kind==="memory"));
    if(s.photos[selected]?.kind==="inside") selected=Math.max(0,s.photos.findIndex(p=>p.kind!=="inside"));
    indoor=s.photos[selected]?.kind==="inside";
  }
  $("title").textContent=document.title=trip.title;
  const seen=stops.filter(z=>visited.has(z.id)).length;
  $("count").textContent="足迹 "+seen+" / "+stops.length+"  ·  "+countPhotos()+" 张照片";
  $("name").textContent=s?.name || "开始一次旅行";
  for(const id of ["back","auto","next","pace"]) $(id).disabled=stops.length<2;
  showPhoto(); progress();
  if(s && announce) toast(index===stops.length-1 && seen===stops.length ? "已走遍全程 · 在相册里回看足迹" : "第 "+(index+1)+" 站 · "+s.name);
}
function stop() {
  direction=0; touring=false; breakUntil=0; hold=null; progress();
}
function move(dir,auto=false) {
  if(stops.length<2 || flying || $("sheet").open) return;
  stop();
  if(indoor && !$("inside").hidden) toggleInside();
  if((dir>0 && position>=stops.length-1)||(dir<0 && position<=0)){
    if(auto) dir=-dir;
    else { toast(dir>0?"已到终点 · 试试返程或路线图":"这里是起点");return; }
  }

  const street=active().photos.findIndex(p=>p.kind==="street");
  if(street>=0){indoor=false; selected=street;showPhoto(); }
  touring=auto; direction=dir; last=performance.now(); progress();
}
function tick(t) {
  const dt=Math.max(0, Math.min(.08,(t-last)/1000));last=t;
  if(direction && t>=breakUntil && !flying) {
    if(breakUntil){
      breakUntil=0;
      const street=active().photos.findIndex(p=>p.kind==="street");
      if(street>=0){indoor=false;selected=street;showPhoto();}
    }
    const target=direction>0 ? Math.floor(position)+1 : Math.ceil(position)-1;
    const leg=legs[direction>0?target-1:target];
    if(!leg){stop();}
    else {
      const step=dt*(shift?Math.max(1.55,modes[speed][1]):modes[speed][1])/leg.seconds;
      if(Math.abs(target-position)<=step) {
        const continuous=touring || hold;
        arrive(target);
        if(!continuous) stop();
        else if(target===0 || target===stops.length-1){
          if(touring) {direction*=-1;breakUntil=t+3600;}
          else stop();
        } else breakUntil=t+(touring?3000:480);
      } else {position+=direction*step;progress();}
    }
  }
  requestAnimationFrame(tick);
}
function toggleTour(){ if(touring || direction) stop(); else move(1,true); }
function pace(){speed=(speed+1)%modes.length;$("pace").textContent=modes[speed][0];}
function fly(index) {
  if(flying||!stops[index])return;
  close();stop();flying=true;
  const start=position,clock=performance.now();
  $("scene").classList.add("fade");
  function frame(t){
    const f=reduced?1:Math.min(1,Math.max(0,(t-clock)/650));
    position=start+(index-start)*f*f*(3-2*f);progress();
    if(f<1) requestAnimationFrame(frame);
    else {
      flying=false;arrive(index);
      $("scene").classList.remove("fade");
    }
  }
  requestAnimationFrame(frame);
}
function toggleInside(){
  if($("inside").hidden)return;
  stop();
  indoor=!indoor;
  selected=active().photos.findIndex(p=>(p.kind==="inside")===indoor);
  showPhoto();
}
function conversation(){
  const s=active();
  if(!s?.dialogue?.length)return;
  const line=s.dialogue[guideLine++%s.dialogue.length];
  const box=openSheet(line.name+" · 旅途角色");
  box.append(el("p",line.text),button("继续漫游",close,"primary"));
  if(s.dialogue.length>1) box.append(button("下一句",conversation));
}
function view(i,idx=0){
  const s=stops[i];
  if(!s?.photos.length)return;
  const photos=s.photos,ph=photos[idx];
  const box=openSheet(s.name,true),img=el("img");
  img.src=ph.src;img.alt=ph.caption||s.name;
  const row=el("div",null,"row");
  if(photos.length>1)row.append(button("← 上一张",()=>view(i,(idx+photos.length-1)%photos.length)),el("span",(idx+1)+" / "+photos.length),button("下一张 →",()=>view(i,(idx+1)%photos.length)));
  box.append(img,el("p",ph.caption||s.note||s.day||""),row);
  row.append(button("回到这里",()=>fly(i),"primary"));
}
function browse(isMap){
  const box=openSheet(isMap?"旅行路线":"回忆相册");
  if(trip.subtitle)box.append(el("p",trip.subtitle));
  if(isMap && stops.length){
    const map=el("canvas"); map.id="largeMap";box.append(map);
    drawMap(map);
    box.append(el("p",(pinned?"北向上 · 实线为导入路线，虚线为示意连接。"+(stops.every(loc)?"":"问号为待定位站点，位置仅作示意。"):"未提供可用坐标，按行程顺序示意。")+" 点击站点前往，不用于导航。","sub"));
    if(legs.some(l=>l.real)){
      const credit=el("a","路线数据 © OpenStreetMap contributors · ODbL","sub");
      credit.href="https://www.openstreetmap.org/copyright";credit.target="_blank";credit.rel="noopener noreferrer";box.append(credit);
    }
  }
  stops.forEach((s,i)=>{
    const b=button("",()=>isMap||!s.photos.length?fly(i):view(i),"place");
    const label=el("span",s.name);
    label.append(el("small",[s.day,confidence(s),s.photos.length+" 张",visited.has(s.id)?"已到访":"未到访"].filter(Boolean).join(" · ")));
    if(!isMap && s.note)label.append(el("small",s.note));
    b.append(el("strong",String(i+1).padStart(2,"0")),label);
    if(s.photos.length){const img=el("img");img.alt="";img.src=s.photos[0].src;b.append(img);}
    box.append(b);
  });
  box.append(el("p","新增或修正站点后，记得导出一份新游戏。","sub"),button("＋ 添加照片",()=>edit(),"primary"));
  if(active())box.append(button("编辑当前地点",()=>edit(current)));
}
async function readPhoto(file){
  const img=new Image(),url=URL.createObjectURL(file);
  try{
    img.src=url;await img.decode();
    const ratio=Math.min(1,2048/Math.max(img.naturalWidth,img.naturalHeight));
    const canvas=el("canvas");
    canvas.width=Math.max(1,Math.round(img.naturalWidth*ratio));canvas.height=Math.max(1,Math.round(img.naturalHeight*ratio));
    const c=canvas.getContext("2d");
    c.fillStyle="white";c.fillRect(0,0,canvas.width,canvas.height);
    c.drawImage(img,0,0,canvas.width,canvas.height);
    return canvas.toDataURL("image/jpeg",.88);
  }finally{URL.revokeObjectURL(url);}
}
function edit(target=-1) {
  const box=openSheet("我的旅程");
  const form=el("form");
  function field(labelText,input){
    const label=el("label",labelText);
    label.append(input); form.append(label);return input;
  }
  const select=field("添加到",el("select"));
  select.add(new Option("新建站点","-1"));
  if(trip.id==="sample-harbour-v1")select.add(new Option("从空白旅程开始（移除示例）","-2"));
  stops.forEach((s,i)=>select.add(new Option((i+1)+" · "+s.name,i)));
  select.value=String(target);
  const title=field("旅程标题",el("input"));title.required=true;
  const name=field("地点名称",el("input"));name.required=true;name.placeholder="例如 码头边的茶室";
  const files=field("照片 · 可多选",el("input"));files.type="file";files.accept="image/jpeg,image/png,image/webp";files.multiple=true;
  const kind=field("照片类型",el("select"));
  for(const [v,k] of [["memory","到站回忆"],["street","沿途街景"],["inside","室内照片"]]) kind.add(new Option(k,v));
  const note=field("当时的故事",el("textarea"));note.rows=2;
  const day=field("日期或时刻（选填）",el("input"));
  const coord=field("纬度, 经度（选填，清空即移除坐标）",el("input"));
  const certainty=field("定位状态",el("select"));
  certainty.add(new Option("大致位置","approximate"));
  certainty.add(new Option("已核实","confirmed"));
  certainty.add(new Option("待确认（仍会保留上面的坐标）","unknown"));
  coord.placeholder="留空可使用示意图";
  function update(){
    const s=stops[Number(select.value)];
    title.value=select.value==="-2"?"我的旅行":trip.title;
    name.value=s?.name||"";day.value=s?.day||"";note.value=s?.note||"";
    coord.value=hasCoords(s)?s.lat+", "+s.lon:"";
    certainty.value=hasCoords(s)?s.confidence:"approximate";
    files.required=!s;
  }
  select.onchange=update;update();
  const error=el("div");error.role="alert";
  const ok=el("button","加入旅程","primary");ok.type="submit";
  form.append(el("small","只在浏览器内处理。新照片和修改需点「导出游戏」保存。更改位置会移除相邻的旧路线。"),error,ok);
  form.onsubmit=async e=>{
    e.preventDefault();
    if(editing||flying)return;
    const index=Number(select.value);
    const raw=coord.value.trim(),pair=raw.split(/[,，]/);
    const [lat,lon]=pair.map(Number);
    if(!name.value.trim()||!title.value.trim()){error.textContent="请填写地点和标题。";return;}
    if(raw&&(pair.length!==2||pair.some(x=>!x.trim())||!(Math.abs(lat)<=90&&Math.abs(lon)<=180))){
      error.textContent="请输入有效的纬度和经度，中间用逗号分隔。";return;
    }
    const photos=[];
    editing=ok.disabled=true;ok.textContent="整理中…";
    try{
      for(const file of files.files){
        if(!["image/jpeg","image/png","image/webp"].includes(file.type))throw Error();
        photos.push({kind:kind.value,src:await readPhoto(file)});
      }
      if(!form.isConnected||!$("sheet").open)return;
      if(index===-2){stops.length=0;visited.clear();trip.id="local-"+Date.now();delete trip.subtitle;}
      const s=stops[index]||{id:"photo-"+Date.now(),photos:[]};
      if(index<0)stops.push(s);
      const dest=index<0?stops.length-1:index;
      trip.title=title.value.trim();s.name=name.value.trim();s.day=day.value.trim();s.note=note.value.trim();
      if(raw?(lat!==s.lat||lon!==s.lon||s.confidence!==certainty.value):hasCoords(s)){
        delete s.approach;
        if(stops[dest+1])delete stops[dest+1].approach;
        if(raw) Object.assign(s,{lat,lon,confidence:certainty.value});
        else {delete s.lat;delete s.lon;s.confidence="unknown";}
      }
      s.photos.push(...photos);
      close();plan();arrive(dest,false);
      toast("修改已加入 · 点「导出游戏」保存");
    }catch{ error.textContent="图片读取失败，请使用 JPG、PNG 或 WebP，试试分批选择。"; }
    finally{editing=ok.disabled=false;ok.textContent="加入旅程";}
  };
  box.append(form);
}
function save(){
  stop();
  const clone=source.cloneNode(true);
  const data=JSON.stringify({...trip,visited:[...visited]}).replace(/</g,"\\u003c");
  clone.querySelector("#trip").textContent=data;
  clone.querySelector("title").textContent=trip.title;
  const url=URL.createObjectURL(new Blob(["<!doctype html>\n",clone.outerHTML],{type:"text/html;charset=utf-8"}));
  const a=el("a"); a.href=url;a.download="memory-walk-"+Date.now()+".html";
  document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(url),60000);
  toast("已请求下载 · 文件中含照片及填写的地点");
}
function help(){
  const box=openSheet("怎么玩");
  for(const [head,body] of [
    ["沿途走走","点箭头走一站，长按连续走，松开停下。点步行切换速度。自动游览会在两端折返，到站稍停。"],
    ["看回忆","点击小地图跳到任意站。到站看旧照，在相册放大。添加街景、室内照或角色对话后，就能体验更多内容。"],
    ["键盘","方向键或 WASD 移动，按住 Shift 加速。空格自动游览或暂停，V 调速，M 地图，G 相册，E 进出室内，T 对话，Esc 关闭或停车。"],
    ["保存旅行","在「＋ 照片」加入新站或补充旧照。在相册底部可更正当前站点。修改后导出 HTML，重新打开下载的文件。照片、故事和坐标随文件一起保存。"],
    ["关于路线","这是沿行程播放的照片游戏。速度是游戏节奏，长距离会压缩。虚线为示意，实线为导入路段。请勿用于现实导航。"]
  ])box.append(el("strong",head),el("p",body));
}
for(const [id,fn] of Object.entries({
  auto:toggleTour,pace,map:()=>browse(true),mini:()=>browse(true),book:()=>browse(false),
  journey:()=>browse(false),help,save,add:()=>edit(),inside:toggleInside,talk:conversation,
  zoom:()=>view(current,selected)
})) $(id).onclick=()=>{if(!flying)fn();};
for(const [id,dir] of [["back",-1],["next",1]]){
  const b=$(id);
  b.onpointerdown=e=>{
    if(e.button!==0||!e.isPrimary||flying)return;
    b.setPointerCapture(e.pointerId);
    move(dir);hold=e.pointerId;downAt=performance.now();
  };
  b.onpointerup=e=>{
    if(hold!==e.pointerId)return;
    if(performance.now()-downAt>320) stop();
    hold=null;
  };
  b.onpointercancel=e=>{if(hold===e.pointerId)stop();};
  b.oncontextmenu=e=>e.preventDefault();
  b.onclick=e=>{if(e.detail===0)move(dir);};
}
const keys={arrowup:1,arrowright:1,w:1,d:1,arrowdown:-1,arrowleft:-1,a:-1,s:-1};
const actions={m:()=>browse(true),g:()=>browse(false),e:toggleInside,t:conversation,v:pace," ":toggleTour,escape:stop};
let shift=false;
window.addEventListener("keydown",e=>{
  if(e.metaKey||e.altKey||e.ctrlKey||$("sheet").open||flying)return;
  const k=e.key.toLowerCase();
  if(k==="shift"){shift=true;return;}
  if(!Object.hasOwn(keys,k)&&!Object.hasOwn(actions,k))return;
  e.preventDefault();if(e.repeat)return;
  if(keys[k]){move(keys[k]);hold=k;downAt=performance.now();}
  else actions[k]();
});
window.addEventListener("keyup",e=>{
  const k=e.key.toLowerCase();
  if(k==="shift")shift=false;
  if(k===hold){
    if(performance.now()-downAt>320)stop();
    hold=null;
  }
});
window.addEventListener("blur",()=>{shift=false;if(direction&&!touring)stop();});
window.addEventListener("resize",()=>{
  if($("photo").hidden)landscape(Math.max(0,current));
  progress(); if($("largeMap")&&$("sheet").open)drawMap($("largeMap"));
});
plan();arrive(stops.length?0:-1,false); requestAnimationFrame(tick);
})();
