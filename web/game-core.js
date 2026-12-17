
"use strict";

/* =========================================================================
   Seeded RNG (mulberry32) — one stream per race, plus one per racer so a
   racer's own "confusion" dice rolls don't perturb any other racer's.
   ========================================================================= */
function mulberry32(seed){
  let a = seed >>> 0;
  return function(){
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function makeRng(seed){
  const f = mulberry32(seed);
  return {
    random: f,
    int: (n) => Math.floor(f() * n),
    range: (a,b) => a + f() * (b - a),
    choice: (arr) => arr[Math.floor(f() * arr.length)],
  };
}

/* =========================================================================
   Racer roster — ported from race_sim.py RACER_POOL.
   ========================================================================= */
const RACER_POOL = [
  {name:"Blacky", color:[40,40,46],   weight:1.05, confusion:0.08},
  {name:"Sunny",  color:[250,205,45], weight:0.92, confusion:0.10},
  {name:"Cocoa",  color:[122,82,48],  weight:1.10, confusion:0.07},
  {name:"Pine",   color:[35,112,72],  weight:1.00, confusion:0.09},
  {name:"Tango",  color:[235,120,35], weight:0.95, confusion:0.12},
  {name:"Ghost",  color:[218,218,224],weight:0.88, confusion:0.11},
  {name:"Sky",    color:[55,140,225], weight:1.00, confusion:0.09},
  {name:"Rosy",   color:[232,72,150], weight:0.90, confusion:0.13},
  {name:"Cherry", color:[216,46,56],  weight:1.02, confusion:0.08},
  {name:"Minty",  color:[70,210,172], weight:0.94, confusion:0.10},
  {name:"Grape",  color:[142,82,202], weight:0.98, confusion:0.11},
  {name:"Coral",  color:[255,132,112],weight:0.90, confusion:0.14},
  {name:"Lime",   color:[172,220,52], weight:0.93, confusion:0.12},
  {name:"Slate",  color:[102,112,132],weight:1.12, confusion:0.06},
  {name:"Amber",  color:[236,166,42], weight:0.96, confusion:0.10},
  {name:"Ruby",   color:[190,32,72],  weight:1.08, confusion:0.07},
];
const rgb = (c) => `rgb(${c[0]},${c[1]},${c[2]})`;
const darker = (c, amt=55) => `rgb(${Math.max(0,c[0]-amt)},${Math.max(0,c[1]-amt)},${Math.max(0,c[2]-amt)})`;
const lighten = (c, amt) => `rgb(${Math.round(c[0]+(255-c[0])*amt)},${Math.round(c[1]+(255-c[1])*amt)},${Math.round(c[2]+(255-c[2])*amt)})`;

const racerPortraits = new Map();
function drawRacerFace(ctx, size, color, angle=0, isYou=false, name=""){
  const portrait = racerPortraits.get(name);
  if(portrait && portrait.complete && portrait.naturalWidth){
    ctx.save();
    ctx.translate(size/2,size/2); ctx.rotate(angle);
    ctx.drawImage(portrait,-size/2,-size/2,size,size);
    ctx.restore();
    if(isYou){
      ctx.save(); ctx.beginPath(); ctx.arc(size*.84,size*.16,size*.095,0,Math.PI*2);
      ctx.fillStyle="#67e8f9"; ctx.fill(); ctx.strokeStyle="#0f172a"; ctx.lineWidth=2; ctx.stroke();
      ctx.restore();
    }
    return;
  }
  const cx = size/2, cy = size/2, r = size*0.44;
  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(angle);
  ctx.translate(-cx, -cy);

  const grad = ctx.createRadialGradient(cx-r*0.38, cy-r*0.42, r*0.08, cx, cy, r*1.05);
  grad.addColorStop(0, lighten(color, 0.7));
  grad.addColorStop(0.5, rgb(color));
  grad.addColorStop(1, darker(color, 60));
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI*2);
  ctx.fillStyle = grad;
  ctx.fill();
  ctx.lineWidth = Math.max(1.5, size*0.03);
  ctx.strokeStyle = darker(color, 85);
  ctx.stroke();

  // faint rotating seam so spin from collisions still reads visually
  ctx.beginPath();
  ctx.strokeStyle = `${darker(color, 35)}`;
  ctx.globalAlpha = 0.35;
  ctx.lineWidth = Math.max(1, size*0.02);
  ctx.arc(cx, cy, r*0.78, 0.15*Math.PI, 0.85*Math.PI);
  ctx.stroke();
  ctx.globalAlpha = 1;

  // glossy specular highlight (view-fixed, not rotated with the marble)
  ctx.restore();
  ctx.save();
  const hlx = cx - r*0.38, hly = cy - r*0.42;
  const hl = ctx.createRadialGradient(hlx, hly, 0, hlx, hly, r*0.55);
  hl.addColorStop(0, "rgba(255,255,255,0.65)");
  hl.addColorStop(1, "rgba(255,255,255,0)");
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI*2);
  ctx.clip();
  ctx.fillStyle = hl;
  ctx.fillRect(0, 0, size, size);
  ctx.restore();

  if (isYou){
    ctx.save();
    ctx.fillStyle = "#0a84ff";
    ctx.strokeStyle = "#08111d";
    ctx.lineWidth = Math.max(1, size*0.02);
    const bx = size*0.82, by = size*0.16, r2 = size*0.11;
    ctx.beginPath();
    for(let i=0;i<5;i++){
      const a1 = -Math.PI/2 + i*(2*Math.PI/5);
      const a2 = a1 + Math.PI/5;
      const x1 = bx + Math.cos(a1)*r2, y1 = by + Math.sin(a1)*r2;
      const x2 = bx + Math.cos(a2)*r2*0.45, y2 = by + Math.sin(a2)*r2*0.45;
      i===0? ctx.moveTo(x1,y1) : ctx.lineTo(x1,y1);
      ctx.lineTo(x2,y2);
    }
    ctx.closePath(); ctx.fill(); ctx.stroke();
    ctx.restore();
  }
}

/* =========================================================================
   Maze generation — DFS spanning tree + loops + rooms + BFS distance field.
   Ported from generate_maze / add_loops / carve_rooms / bfs_distance_field.
   ========================================================================= */
function generateMaze(cols, rows, rng){
  const openRight = Array.from({length:rows}, ()=>new Array(Math.max(0,cols-1)).fill(false));
  const openDown  = Array.from({length:Math.max(0,rows-1)}, ()=>new Array(cols).fill(false));
  const visited   = Array.from({length:rows}, ()=>new Array(cols).fill(false));
  const start = [0, rng.int(cols)];
  const stack = [start];
  visited[start[0]][start[1]] = true;
  while(stack.length){
    const [r,c] = stack[stack.length-1];
    const nb = [];
    if (c>0 && !visited[r][c-1]) nb.push(["L",r,c-1]);
    if (c<cols-1 && !visited[r][c+1]) nb.push(["R",r,c+1]);
    if (r>0 && !visited[r-1][c]) nb.push(["U",r-1,c]);
    if (r<rows-1 && !visited[r+1][c]) nb.push(["D",r+1,c]);
    if (!nb.length){ stack.pop(); continue; }
    const [dir,nr,nc] = nb[rng.int(nb.length)];
    visited[nr][nc] = true;
    if (dir==="L") openRight[r][c-1] = true;
    else if (dir==="R") openRight[r][c] = true;
    else if (dir==="U") openDown[r-1][c] = true;
    else openDown[r][c] = true;
    stack.push([nr,nc]);
  }
  return {openRight, openDown};
}
function addLoops(openRight, openDown, cols, rows, rng, p=0.12){
  for(let r=0;r<rows;r++) for(let c=0;c<cols-1;c++)
    if (!openRight[r][c] && rng.random()<p) openRight[r][c]=true;
  for(let r=0;r<rows-1;r++) for(let c=0;c<cols;c++)
    if (!openDown[r][c] && rng.random()<p) openDown[r][c]=true;
}
function carveRooms(openRight, openDown, cols, rows, rng){
  const roomCount = Math.max(2, Math.floor((cols*rows)/45));
  for(let i=0;i<roomCount;i++){
    const rw = 2 + rng.int(2), rh = 2 + rng.int(2);
    if (cols<=rw || rows<=rh) continue;
    const c0 = cols-rw-1>0 ? rng.int(cols-rw-1) : 0;
    const r0 = rows-rh-1>0 ? rng.int(rows-rh-1) : 0;
    for(let r=r0;r<r0+rh;r++) for(let c=c0;c<c0+rw-1;c++) openRight[r][c]=true;
    for(let r=r0;r<r0+rh-1;r++) for(let c=c0;c<c0+rw;c++) openDown[r][c]=true;
  }
}
function bfsDistanceField(openRight, openDown, cols, rows, finishCell){
  const dist = Array.from({length:rows}, ()=>new Array(cols).fill(null));
  const [fr,fc] = finishCell;
  dist[fr][fc] = 0;
  const q = [[fr,fc]]; let qi = 0;
  while(qi<q.length){
    const [r,c] = q[qi++];
    const d = dist[r][c];
    if (c>0 && openRight[r][c-1] && dist[r][c-1]===null){ dist[r][c-1]=d+1; q.push([r,c-1]); }
    if (c<cols-1 && openRight[r][c] && dist[r][c+1]===null){ dist[r][c+1]=d+1; q.push([r,c+1]); }
    if (r>0 && openDown[r-1][c] && dist[r-1][c]===null){ dist[r-1][c]=d+1; q.push([r-1,c]); }
    if (r<rows-1 && openDown[r][c] && dist[r+1][c]===null){ dist[r+1][c]=d+1; q.push([r+1,c]); }
  }
  return dist;
}
function openNeighbors(r,c,openRight,openDown,cols,rows){
  const out = [];
  if (c>0 && openRight[r][c-1]) out.push([r,c-1]);
  if (c<cols-1 && openRight[r][c]) out.push([r,c+1]);
  if (r>0 && openDown[r-1][c]) out.push([r-1,c]);
  if (r<rows-1 && openDown[r][c]) out.push([r+1,c]);
  return out;
}

/* =========================================================================
   Geometry
   ========================================================================= */
function makeGeo(w, cols, rows){
  const borderW = w*0.05;
  const cell = (w - 2*borderW)/cols;
  const wallThickness = cell*0.16;
  const racerRadius = (cell - wallThickness)*0.30;
  const topBorder = borderW;
  const finishDepth = cell*1.3;
  const bottomBorder = borderW;
  const imgH = topBorder + rows*cell + finishDepth + bottomBorder;
  return {
    cols, rows, w, borderW, cell, wallThickness, racerRadius, topBorder, finishDepth, bottomBorder, imgH,
    cellLeft:(c)=>borderW + c*cell,
    cellTop:(r)=>topBorder + r*cell,
    cellCenter(r,c){ return [this.cellLeft(c)+cell/2, this.cellTop(r)+cell/2]; },
    finishZoneCenter(finishCol){
      const x = this.cellLeft(finishCol)+cell/2;
      const y = topBorder + rows*cell + finishDepth/2;
      return [x,y];
    }
  };
}
function buildWallSegments(geo, openRight, openDown, finishCol){
  const {cols, rows, cell} = geo;
  const left = geo.borderW, right = geo.w-geo.borderW;
  const top = geo.topBorder, bottom = geo.topBorder + rows*cell;
  const zoneBottom = bottom + geo.finishDepth;
  const segs = [[left,top,right,top]];
  const fx0 = geo.cellLeft(finishCol), fx1 = fx0+cell;
  if (fx0>left) segs.push([left,bottom,fx0,bottom]);
  if (fx1<right) segs.push([fx1,bottom,right,bottom]);
  segs.push([left,bottom,left,zoneBottom]);
  segs.push([right,bottom,right,zoneBottom]);
  segs.push([left,zoneBottom,right,zoneBottom]);
  segs.push([left,top,left,bottom]);
  segs.push([right,top,right,bottom]);
  for(let r=0;r<rows;r++) for(let c=0;c<cols-1;c++)
    if (!openRight[r][c]){ const x=geo.cellLeft(c+1); segs.push([x,geo.cellTop(r),x,geo.cellTop(r)+cell]); }
  for(let r=0;r<rows-1;r++) for(let c=0;c<cols;c++)
    if (!openDown[r][c]){ const y=geo.cellTop(r+1); segs.push([geo.cellLeft(c),y,geo.cellLeft(c)+cell,y]); }
  return segs;
}

/* =========================================================================
   Simulation — circle-body physics (collision is circle-based for numeric
   robustness; racers are still drawn as rotated squares, with spin driven
   by an angular-velocity approximation from tangential collision impulse,
   for the same "reads as real hits" look as the video pipeline's square
   pymunk bodies without needing full polygon collision in the browser).
   ========================================================================= */
const PHYSICS_HZ = 120;
const DT = 1/PHYSICS_HZ;
const ARENA_PRESETS = { s:{cols:6, rowsBase:12}, m:{cols:7, rowsBase:15}, l:{cols:8, rowsBase:19} };
const MAZE_ARENAS = [
  {id:"classic", name:"Neon Labyrinth", description:"Tight turns, hidden shortcuts, close finishes.", accent:"#57d9ff", icon:"◈"},
  {id:"open_rooms", name:"Garden Circuit", description:"Open chambers with room to overtake.", accent:"#53e1b7", icon:"▦"},
  {id:"switchback", name:"Amber Switchback", description:"Sweeping lanes and alternating hairpin turns.", accent:"#ffc368", icon:"⇄"},
  {id:"crossroads", name:"Violet Crossroads", description:"Fast central lanes meet branching routes.", accent:"#b89aff", icon:"✣"},
  {id:"aurora_loops", name:"Aurora Loops", description:"Looping chambers with alternating exits.", accent:"#ff9ed5", icon:"∞",isNew:true},
  {id:"pulse_grid", name:"Pulse Grid", description:"Parallel sprints meet staggered crossovers.", accent:"#98e46e", icon:"▥",isNew:true},
];

const MAZE_ROW_SCALE = {classic:1, open_rooms:1.2, switchback:.6, crossroads:1.4, aurora_loops:{s:1,m:.78,l:.8}, pulse_grid:1.25};
const rowScale=(kind,size)=>{const s=MAZE_ROW_SCALE[kind]??1;return typeof s==="number"?s:(s[size]??1);};

function buildMazeLayout(cols, rows, rng, kind){
  if(kind==='aurora_loops'){
    const openRight=Array.from({length:rows},()=>Array(cols-1).fill(true));
    const openDown=Array.from({length:rows-1},()=>Array(cols).fill(true));
    const reverse=rng.int(2);
    for(let band=0;band<rows-2;band+=4){
      // A central divider can be rounded on either side; the next chamber
      // has a two-cell exit, so no starting cell can become an isolated pocket.
      if(band+1<rows-1)for(let c=1;c<cols-1;c++)openDown[band+1][c]=false;
      if(band+3<rows-2)for(let c=0;c<cols;c++)
        openDown[band+3][c]=(Math.floor(band/4)+reverse)%2===0?c<2:c>=cols-2;
    }
    return {openRight,openDown};
  }
  if(kind==='pulse_grid'){
    const openRight=Array.from({length:rows},(_,r)=>Array.from({length:cols-1},(_,c)=>r<2||r>=rows-2||c%2===0));
    const openDown=Array.from({length:rows-1},()=>Array(cols).fill(true));
    const reverse=rng.int(2),mid=Math.floor(cols/2);
    for(let r=2;r<rows-2;r+=4){
      for(let c=0;c<cols-1;c++){openRight[r][c]=true;openRight[r+1][c]=true;}
      for(let c=0;c<cols;c++)openDown[r][c]=(Math.floor(r/4)+reverse)%2===0?c>=mid:c<mid;
    }
    return {openRight,openDown};
  }
  if(kind === "switchback"){
    // Two-cell-wide lanes join at alternating ends. Every cell has a path
    // to every other cell; the last band remains open to any finish column.
    const openRight=Array.from({length:rows},()=>Array(cols-1).fill(true));
    const reverse=rng.int(2);
    const openDown=Array.from({length:rows-1},(_,r)=>Array.from({length:cols},(_,c)=>
      r%2===0 || ((Math.floor(r/2)+reverse)%2===0 ? c<2 : c>=cols-2)));
    return {openRight,openDown};
  }
  const maze=generateMaze(cols,rows,rng);
  const {openRight,openDown}=maze;
  addLoops(openRight,openDown,cols,rows,rng,kind==="open_rooms"?.20:.12);
  carveRooms(openRight,openDown,cols,rows,rng);
  if(kind==="open_rooms"){
    for(let r=2;r<rows-2;r+=5){
      const c0=rng.int(Math.max(1,cols-3));
      for(let rr=r;rr<Math.min(rows-1,r+3);rr++){
        for(let c=c0;c<Math.min(cols-1,c0+3);c++) openRight[rr][c]=true;
        if(rr<r+2) for(let c=c0;c<Math.min(cols,c0+4);c++) openDown[rr][c]=true;
      }
    }
  }
  if(kind==="crossroads"){
    const mid=Math.floor(cols/2);
    for(let r=0;r<rows-1;r++) for(const c of [mid-1,mid]) openDown[r][c]=true;
    for(let r=3;r<rows;r+=5){
      for(let c=0;c<cols-1;c++) openRight[r][c]=true;
      if(r+1<rows) for(let c=0;c<cols-1;c++) openRight[r+1][c]=true;
    }
  }
  return maze;
}

function buildRace(seed, roster, arenaSize, arenaKind="classic", battle=false){
  if(!MAZE_ARENAS.some(arena=>arena.id===arenaKind)) arenaKind="classic";
  const rng = makeRng(seed);
  const preset = ARENA_PRESETS[arenaSize] || ARENA_PRESETS.m;
  const n = roster.length;
  const cols = preset.cols;
  // Layouts drain at different rates; scale their height so every arena
  // lands near the same race length for a given size (seed-batch audit).
  const rows = Math.max(8, Math.min(28, Math.round((preset.rowsBase + Math.floor((n-6)/2))*rowScale(arenaKind,arenaSize))));

  // Keep all 32 seed bits: floating multiplication loses low bits for large seeds.
  const mazeRng = makeRng(Math.imul(seed,2654435761) >>> 0);
  const {openRight, openDown} = buildMazeLayout(cols, rows, mazeRng, arenaKind);
  const finishCol = mazeRng.int(cols);
  if(battle) openDownhillRoutes(openRight, openDown, cols, rows, finishCol, makeRng((seed^0xb4771e)>>>0));
  const finishCell = [rows-1, finishCol];
  const distField = bfsDistanceField(openRight, openDown, cols, rows, finishCell);
  const candidates = [];
  for(let r=0;r<Math.max(2,Math.ceil(n/cols));r++) for(let c=0;c<cols;c++) candidates.push([r,c]);
  candidates.sort((a,b)=>distField[a[0]][a[1]]-distField[b[0]][b[1]] || a[0]-b[0] || a[1]-b[1]);
  let spawnCells=candidates.slice(0,n), bestSpread=Infinity, bestDepth=Infinity;
  for(let i=0;i<=candidates.length-n;i++){
    const group=candidates.slice(i,i+n);
    const spread=distField[group[n-1][0]][group[n-1][1]]-distField[group[0][0]][group[0][1]];
    const depth=group.reduce((sum,p)=>sum+p[0],0);
    if(spread<bestSpread || (spread===bestSpread && depth<bestDepth)){
      spawnCells=group; bestSpread=spread; bestDepth=depth;
    }
  }
  const startRng=makeRng((seed^0x51f15e)>>>0);
  for(let i=spawnCells.length-1;i>0;i--){const j=startRng.int(i+1); [spawnCells[i],spawnCells[j]]=[spawnCells[j],spawnCells[i]];}

  const stageW = 900; // logical px, canvas scales to container via devicePixelRatio
  const geo = makeGeo(stageW, cols, rows);
  const walls = buildWallSegments(geo, openRight, openDown, finishCol);
  const [fzx, fzy] = geo.finishZoneCenter(finishCol);

  const racers = roster.map((r,i)=>{
    const [sr,sc] = spawnCells[i];
    const [cx,cy] = geo.cellCenter(sr,sc);
    const prng = makeRng((seed + i*97 + 13) >>> 0);
    return {
      ...r, idx:i,
      x: cx + prng.range(-6,6), y: cy + prng.range(-6,6),
      vx:0, vy:0, angle: prng.range(0, Math.PI*2), angularVel:0,
      lastCell:[sr,sc], target:[cx,cy],
      finished:false, active:true, finishStep:null,
      recoveryUntil:0, rng:prng,
      stuckCheckPos:null, stuckCounter:0,
      progressLastDist:null, progressStall:0,
    };
  });

  function recomputeTarget(rc){
    const [r,c] = rc.lastCell;
    if (r===finishCell[0] && c===finishCell[1]){ rc.target=[fzx,fzy]; return false; }
    const cands = openNeighbors(r,c,openRight,openDown,cols,rows);
    if (!cands.length) return false;
    let best = Infinity;
    for (const [nr,nc] of cands) if (distField[nr][nc]<best) best = distField[nr][nc];
    const bestCands = cands.filter(([nr,nc])=>distField[nr][nc]===best);
    let choice;
    if (cands.length>1 && rc.rng.random()<rc.confusion) choice = cands[rc.rng.int(cands.length)];
    else choice = bestCands[rc.rng.int(bestCands.length)];
    rc.target = geo.cellCenter(choice[0], choice[1]);
    return cands.length>1;
  }
  racers.forEach(recomputeTarget);

  return {
    seed, arenaKind, geo, walls, racers, finishCell, finishCol, fzx, fzy, cols, rows,
    openRight, openDown, distField,
    spawnCells, viewportH:Math.min(1180,geo.imgH), cameraY:0, followYou:false,
    recomputeTarget,
    step:0, winner:null, finishedCount:0, finishOrder:[], finishTarget:1, complete:false, bumps:[],
  };
}

const MAX_SPEED_FACTOR = 1/0.42;
const STEER_GAIN = 7.5;
const JITTER_HZ_SCALE = 3.0;
const REPEL_RADIUS_CELLS = 1.6;
const REPEL_STRENGTH = 1200.0;
const RECOVERY_STEPS = Math.round(0.30*PHYSICS_HZ);
const RECOVERY_MIN = 0.12;
const JUNCTION_HESITATE_STEPS = Math.round(0.15*PHYSICS_HZ);
const STUCK_CHECK_STEPS = Math.round(0.5*PHYSICS_HZ);
const PROGRESS_CHECK_STEPS = Math.round(1.2*PHYSICS_HZ);

function wallBlocks(race, from, to, radius=0){
  const pad = race.geo.wallThickness/2 + radius;
  return race.walls.some(([x1,y1,x2,y2])=>{
    if(Math.max(from[0],to[0])<Math.min(x1,x2)-pad || Math.min(from[0],to[0])>Math.max(x1,x2)+pad ||
       Math.max(from[1],to[1])<Math.min(y1,y2)-pad || Math.min(from[1],to[1])>Math.max(y1,y2)+pad) return false;
    let lo=0, hi=1;
    const mins=[Math.min(x1,x2)-pad, Math.min(y1,y2)-pad];
    const maxs=[Math.max(x1,x2)+pad, Math.max(y1,y2)+pad];
    for(let k=0;k<2;k++){
      const delta=to[k]-from[k];
      if(Math.abs(delta)<1e-9){ if(from[k]<mins[k]||from[k]>maxs[k]) return false; }
      else {
        let a=(mins[k]-from[k])/delta, b=(maxs[k]-from[k])/delta;
        if(a>b) [a,b]=[b,a];
        lo=Math.max(lo,a); hi=Math.min(hi,b);
        if(lo>hi) return false;
      }
    }
    return true;
  });
}

function updateRaceCamera(sim, focusY, worldH){
  const maxY=Math.max(0,worldH-sim.viewportH);
  const target=Math.max(0,Math.min(maxY,focusY-sim.viewportH*.42));
  const smoothed=sim.complete ? target : sim.cameraY+(target-sim.cameraY)*.045;
  // Fast drops can outrun smoothing in a short landscape viewport. Keep
  // the followed sprite inside the frame while retaining smooth tracking.
  const radius=sim.geo?.racerRadius??sim.racerRadius??0;
  const margin=Math.min(sim.viewportH/2,Math.max(sim.viewportH*.12,radius*1.4));
  const framed=Math.max(focusY-sim.viewportH+margin,Math.min(focusY-margin,smoothed));
  sim.cameraY=Math.max(0,Math.min(maxY,framed));
}

function recordFinishCrossings(sim, active, previousY, radius, lineY){
  const centerLine=lineY-radius;
  // A racer knocked out earlier in this step cannot still cross the line.
  const crossings=active.filter(r=>r.active&&r.y>=centerLine).map(r=>{
    const start=previousY.get(r), travelled=r.y-start;
    const fraction=start>=centerLine?0:Math.max(0,Math.min(1,(centerLine-start)/travelled));
    return {r,fraction};
  });
  // Interpolate within this physics step; roster order only breaks exact ties.
  crossings.sort((a,b)=>a.fraction-b.fraction || a.r.idx-b.r.idx);
  for(const {r,fraction} of crossings){
    r.finished=true; r.active=false; r.finishStep=sim.step-1+fraction;
    sim.finishOrder.push(r.idx);
    sim.finishedCount++;
    if(!sim.winner) sim.winner=r;
    sim.resultReason="finish";
  }
  const target=Math.min(sim.racers.length,Math.max(1,Math.floor(sim.finishTarget)||1));
  sim.complete=sim.finishedCount>=target;
}

function drawSelectedRacerIndicator(ctx,sim,youIdx,width,viewportH,cameraY,radius,view=null){
  const selected=sim.racers[youIdx];
  if(!selected) return;
  const frame=view||{x:0,y:cameraY,w:width,h:viewportH,zoom:1},pose=renderPose(sim,selected);
  const above=pose.y+radius<frame.y,below=pose.y-radius>frame.y+frame.h;
  const left=pose.x+radius<frame.x,right=pose.x-radius>frame.x+frame.w;
  if(!above&&!below&&!left&&!right) return;
  const font=Math.max(14,width*.022), badgeW=font*10.5, badgeH=font*2.1;
  const x=motionClamp((pose.x-frame.x)*frame.zoom,badgeW/2+8,width-badgeW/2-8);
  const y=above?badgeH/2+10:below?viewportH-badgeH/2-10:motionClamp((pose.y-frame.y)*frame.zoom,badgeH/2+10,viewportH-badgeH/2-10);
  ctx.save();
  ctx.beginPath();ctx.roundRect(x-badgeW/2,y-badgeH/2,badgeW,badgeH,10);
  ctx.fillStyle="rgba(8,18,32,.94)";ctx.fill();ctx.strokeStyle="#67e8f9";ctx.lineWidth=2;ctx.stroke();
  ctx.fillStyle="#e9f8ff";ctx.textAlign="center";ctx.textBaseline="middle";
  ctx.font=`700 ${font}px system-ui,sans-serif`;
  ctx.fillText(`${above?"↑":below?"↓":left?"←":"→"} YOU · ${selected.name}`,x,y);
  ctx.restore();
}

function recordTrails(sim){
  if(sim.step%6!==0) return;
  for(const racer of sim.racers){
    racer.trail ||= [];
    racer.trail.push([racer.x,racer.y,Math.hypot(racer.vx,racer.vy),sim.step*DT]);
    if(racer.trail.length>18) racer.trail.shift();
  }
}

const motionClamp=(value,min,max)=>Math.max(min,Math.min(max,value));
function motionSpeedReference(sim){return sim.geo?sim.geo.cell*2.4:760;}
function speedEnergy(sim,racer){return motionClamp(Math.hypot(racer.vx,racer.vy)/motionSpeedReference(sim),0,1.3);}
function registerImpact(sim,racer,tSec,x,y,nx,ny,speed,kind,other=null){
  const intensity=motionClamp(speed/motionSpeedReference(sim),0,1);
  if(intensity<.045)return;
  const previous=racer.impact;
  // Resting contacts cannot keep restarting the spring or flood the particles.
  if(previous&&tSec-previous.born<.055&&intensity<previous.intensity*1.3)return;
  const impact={born:tSec,intensity,nx,ny,speed};
  racer.impact=impact;
  if(other)other.impact={...impact,nx:-nx,ny:-ny};
  if(sim.bumps.length>=64)sim.bumps.shift();
  sim.bumps.push({...impact,x,y,kind,racerIdx:racer.idx,otherIdx:other?.idx});
}
function racerMotion(sim,racer,tSec){
  if(sim.reducedMotion)return {sx:1,sy:1,axis:0,offset:0};
  const impact=racer.impact,age=impact?tSec-impact.born:1;
  if(age>=0&&age<.45){
    const spring=Math.cos(age*24)*Math.exp(-age*10)*impact.intensity;
    const sx=1-.23*spring;
    return {sx,sy:1/sx,axis:Math.atan2(impact.ny,impact.nx),
      offset:Math.sin(Math.min(1,age/.18)*Math.PI)*impact.intensity*.12};
  }
  const sx=1+Math.max(0,speedEnergy(sim,racer)-.3)*.065;
  return {sx,sy:1/sx,axis:Math.atan2(racer.vy,racer.vx),offset:0};
}
function trailMetrics(sim,racer){
  const energy=speedEnergy(sim,racer),quality=sim.effectsQuality??2;
  return {energy,segments:Math.min([7,12,18][quality],Math.round(3+energy*13)),opacity:motionClamp((energy-.12)*.35,0,.38)};
}
function renderView(sim){
  const w=sim.geo?.w??sim.stageW,h=sim.viewportH||sim.geo.imgH;
  return !sim.reducedMotion&&sim.cameraView?sim.cameraView:{x:0,y:renderCamera(sim)||0,w,h,zoom:1};
}
function trackVisible(x,y,view,pad=0){return !view||(x+pad>=view.x&&x-pad<=view.x+view.w&&y+pad>=view.y&&y-pad<=view.y+view.h);}
function beginTrackFrame(ctx,sim,offscreen){
  const view=renderView(sim),w=sim.geo?.w??sim.stageW,h=sim.viewportH||sim.geo.imgH;
  ctx.clearRect(0,0,w,h);
  ctx.drawImage(offscreen,view.x,view.y,view.w,view.h,0,0,w,h);
  ctx.save();ctx.scale(view.zoom,view.zoom);ctx.translate(-view.x,-view.y);
  return view;
}

function captureRenderState(sim,tSec){
  sim.previousCameraY=sim.cameraY;
  for(const racer of sim.racers){racer.previousX=racer.x;racer.previousY=racer.y;racer.previousAngle=racer.angle;}
  for(const blade of sim.blades||[])blade.previousAngle=blade.angle;
  // Effect lifetime follows the simulation clock, including headless runs.
  // Drawing a frame must never mutate the simulation.
  sim.bumps=sim.bumps.filter(b=>tSec-b.born<=.45);
}
function renderFraction(sim){return sim.complete||sim.reducedMotion?1:Math.max(0,Math.min(1,sim.renderAlpha??1));}
function renderPose(sim,racer){
  const alpha=renderFraction(sim);
  const blend=(before,now)=>(before??now)+((now)-(before??now))*alpha;
  return {x:blend(racer.previousX,racer.x),y:blend(racer.previousY,racer.y),angle:blend(racer.previousAngle,racer.angle)};
}
function renderCamera(sim){return (sim.previousCameraY??sim.cameraY)+(sim.cameraY-(sim.previousCameraY??sim.cameraY))*renderFraction(sim);}
function drawImpacts(ctx,sim,radius,tSec,view){
  if(sim.reducedMotion)return;
  ctx.save();ctx.lineCap="round";
  let budget=[12,28,48][sim.effectsQuality??2];
  for(let b=sim.bumps.length-1;b>=0&&budget>0;b--){
    const bump=sim.bumps[b];
    const age=tSec-bump.born;
    if(age<0||age>.42||!trackVisible(bump.x,bump.y,view,radius*4))continue;
    const fade=1-age/.42,force=bump.intensity,reach=radius*(.2+age*(2+force*4));
    ctx.globalAlpha=fade*force*.8;
    ctx.strokeStyle=bump.kind==="racer"?"#ffb0cb":bump.kind==="blade"?"#bba8ff":"#ffe0a1";
    ctx.lineWidth=(1+force*1.8)*fade+.3;
    ctx.beginPath();ctx.arc(bump.x,bump.y,reach,0,Math.PI*2);ctx.stroke();budget--;
    const count=Math.min(budget,2+Math.floor(force*7));
    const normal=Math.atan2(bump.ny??0,bump.nx??1);
    for(let i=0;i<count;i++){
      const angle=normal+(i/(Math.max(1,count-1))-.5)*Math.PI*1.4;
      const travel=age*radius*(4+force*10)*(1+(i%3)*.2),tail=radius*(.15+force*.4)*fade;
      const px=bump.x+Math.cos(angle)*travel,py=bump.y+Math.sin(angle)*travel+age*age*radius*3;
      ctx.beginPath();ctx.moveTo(px,py);ctx.lineTo(px-Math.cos(angle)*tail,py-Math.sin(angle)*tail);ctx.stroke();
    }
    budget-=count;
  }
  ctx.restore();
}
function drawTrackRacer(ctx,sim,racer,radius,youIdx,tSec,view){
  const pose=renderPose(sim,racer),you=racer.idx===youIdx,size=radius*2.35;
  if(!trackVisible(pose.x,pose.y,view,radius*2.5))return;
  const motion=racerMotion(sim,racer,tSec);
  ctx.save();ctx.translate(pose.x,pose.y);
  ctx.fillStyle="rgba(0,0,0,.3)";ctx.beginPath();ctx.ellipse(0,radius*.65,radius*.95,radius*.45,0,0,Math.PI*2);ctx.fill();
  if(you){
    const pulse=sim.reducedMotion?1:1+Math.sin(tSec*4)*.045;
    ctx.beginPath();ctx.arc(0,0,radius*1.35*pulse,0,Math.PI*2);
    ctx.strokeStyle="#d4f779";ctx.lineWidth=Math.max(1.6,radius*.09);ctx.stroke();
    ctx.fillStyle="#d4f779";ctx.font=`700 ${Math.max(9,radius*.5)}px system-ui,sans-serif`;ctx.textAlign="center";
    ctx.fillText("YOU",0,-radius*1.65);
  }
  ctx.rotate(motion.axis);ctx.translate(radius*motion.offset,0);ctx.scale(motion.sx,motion.sy);ctx.rotate(-motion.axis);
  ctx.translate(-size/2,-size/2);drawRacerFace(ctx,size,racer.color,pose.angle,false,racer.name);
  ctx.restore();
}
function drawTrails(ctx,sim,radius,youIdx,view){
  if(sim.reducedMotion)return;
  ctx.save(); ctx.lineCap="round"; ctx.lineJoin="round";
  for(const racer of sim.racers){
    const metrics=trailMetrics(sim,racer),pose=renderPose(sim,racer);
    if(!racer.active||!racer.trail||metrics.opacity<=0)continue;
    const points=racer.trail.slice(-metrics.segments).filter(p=>sim.step*DT-(p[3]??0)<.85);
    points.push([pose.x,pose.y]);
    if(points.length<3||!points.some(p=>trackVisible(p[0],p[1],view,radius*3)))continue;
    const color=racer.idx===youIdx?[212,247,121]:racer.color,edges=[];
    for(let i=0;i<points.length;i++){
      const prev=points[Math.max(0,i-1)],next=points[Math.min(points.length-1,i+1)];
      const dx=next[0]-prev[0],dy=next[1]-prev[1],length=Math.hypot(dx,dy)||1;
      const width=radius*.42*metrics.energy*i/(points.length-1);
      edges.push({x:points[i][0],y:points[i][1],nx:-dy/length*width,ny:dx/length*width});
    }
    const first=points[0],last=points[points.length-1];
    const gradient=ctx.createLinearGradient(first[0],first[1],last[0]+.01,last[1]);
    gradient.addColorStop(0,`rgba(${color.join(',')},0)`);gradient.addColorStop(1,`rgba(${color.join(',')},${metrics.opacity})`);
    ctx.fillStyle=gradient;ctx.beginPath();
    edges.forEach((e,i)=>{if(i===0)ctx.moveTo(e.x+e.nx,e.y+e.ny);else ctx.lineTo(e.x+e.nx,e.y+e.ny);});
    for(let i=edges.length-1;i>=0;i--){const e=edges[i];ctx.lineTo(e.x-e.nx,e.y-e.ny);}
    ctx.closePath();ctx.fill();
    if(metrics.energy>.75&&(sim.effectsQuality??2)>0&&trackVisible(pose.x,pose.y,view,radius*4)){
      const angle=Math.atan2(racer.vy,racer.vx),dx=Math.cos(angle),dy=Math.sin(angle);
      ctx.strokeStyle=rgb(color);ctx.lineWidth=1.1;
      for(let i=0;i<2;i++){
        const phase=(sim.step*DT*3+racer.idx*.27+i*.5)%1,side=(i?1:-1)*radius*1.4;
        const behind=radius*(1+phase*2.8),x=pose.x-dx*behind-dy*side,y=pose.y-dy*behind+dx*side;
        ctx.globalAlpha=Math.sin(phase*Math.PI)*.45;
        ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x-dx*radius*metrics.energy,y-dy*radius*metrics.energy);ctx.stroke();
      }
      ctx.globalAlpha=1;
    }
  }
  ctx.restore();
}

function navigationTarget(race, rc){
  const {geo}=race;
  rc.motionHistory ||= [];
  if(race.step%30===0){
    rc.motionHistory.push([rc.x,rc.y]);
    if(rc.motionHistory.length>7) rc.motionHistory.shift();
    if(rc.motionHistory.length===7 && race.step>=(rc.escapeUntil||0)){
      const span=Math.max(...[0,1].map(k=>Math.max(...rc.motionHistory.map(p=>p[k]))-Math.min(...rc.motionHistory.map(p=>p[k]))));
      if(span<geo.racerRadius*1.5){
        const choices=openNeighbors(...rc.lastCell,race.openRight,race.openDown,race.cols,race.rows);
        const others=race.racers.filter(r=>r!==rc&&r.active);
        const score=cell=>{
          const p=geo.cellCenter(...cell);
          const room=Math.min(geo.cell*3,...others.map(r=>Math.hypot(p[0]-r.x,p[1]-r.y)));
          return room+Math.min(geo.cell,Math.hypot(p[0]-rc.target[0],p[1]-rc.target[1]))*.5;
        };
        choices.sort((a,b)=>score(b)-score(a));
        if(choices.length){
          rc.escapeTarget=geo.cellCenter(...choices[0]);
          rc.escapeUntil=race.step+102;
          const dx=rc.escapeTarget[0]-rc.x,dy=rc.escapeTarget[1]-rc.y,dist=Math.hypot(dx,dy)||1;
          rc.vx+=dx/dist*geo.cell*.9; rc.vy+=dy/dist*geo.cell*.9;
          rc.motionHistory=[];
        }
      }
    }
  }
  const target=race.step<(rc.escapeUntil||0)?rc.escapeTarget:rc.target;
  return wallBlocks(race,[rc.x,rc.y],target,geo.racerRadius*.85)?geo.cellCenter(...rc.lastCell):target;
}

function stepRace(race, tSec){
  if(race.complete) return;
  captureRenderState(race,tSec);
  const {geo, racers, walls} = race;
  race.step++;
  const step = race.step;
  const MAX_SPEED = geo.cell*MAX_SPEED_FACTOR;
  const SLOWDOWN_RADIUS = geo.cell*0.55;
  const REPEL_RADIUS = geo.cell*REPEL_RADIUS_CELLS;
  const REPEL_GATE = MAX_SPEED*0.25;

  const active = racers.filter(r=>r.active);
  const previousY = new Map(active.map(r=>[r,r.y]));
  const repel = new Map(active.map(r=>[r,[0,0]]));
  for(let a=0;a<active.length;a++) for(let b=a+1;b<active.length;b++){
    const ra=active[a], rb=active[b];
    const dx=ra.x-rb.x, dy=ra.y-rb.y;
    const d=Math.hypot(dx,dy);
    if (d>0 && d<REPEL_RADIUS){
      const nx=dx/d, ny=dy/d;
      const closing = -((ra.vx-rb.vx)*nx + (ra.vy-rb.vy)*ny);
      if (closing>REPEL_GATE) continue;
      if (wallBlocks(race,[ra.x,ra.y],[rb.x,rb.y])) continue;
      const strength = REPEL_STRENGTH*(1-d/REPEL_RADIUS);
      const fa = repel.get(ra), fb = repel.get(rb);
      fa[0]+=nx*strength; fa[1]+=ny*strength;
      fb[0]-=nx*strength; fb[1]-=ny*strength;
    }
  }

  for (const rc of active){
    const [rr,cc] = [
      Math.min(race.rows-1, Math.max(0, Math.floor((rc.y-geo.topBorder)/geo.cell))),
      Math.min(race.cols-1, Math.max(0, Math.floor((rc.x-geo.borderW)/geo.cell))),
    ];
    const changedCell=(rr!==rc.lastCell[0] || cc!==rc.lastCell[1]) && rc.y < geo.topBorder+race.rows*geo.cell;
    if (changedCell){
      rc.lastCell=[rr,cc];
      if (race.recomputeTarget(rc)) rc.recoveryUntil = Math.max(rc.recoveryUntil, step+JUNCTION_HESITATE_STEPS);
    }
    if(race.battle && (changedCell || step%BATTLE_DECISION_STEPS===rc.idx%BATTLE_DECISION_STEPS)) battleRetarget(race,rc,tSec);

    const [tx,ty] = navigationTarget(race, rc);
    const dx=tx-rc.x, dy=ty-rc.y;
    const dist = Math.hypot(dx,dy)||1;
    const speedScale = Math.min(1, Math.max(0.35, dist/SLOWDOWN_RADIUS));
    const speedMult = 1 + (1-rc.weight)*0.6;
    const steerMult = 1 - (rc.weight-1)*0.5;
    const desiredVx = dx/dist*MAX_SPEED*speedMult*speedScale;
    const desiredVy = dy/dist*MAX_SPEED*speedMult*speedScale;
    let steerGain = STEER_GAIN*steerMult;
    if (step < rc.recoveryUntil){
      const remaining = (rc.recoveryUntil-step)/RECOVERY_STEPS;
      steerGain *= RECOVERY_MIN + (1-RECOVERY_MIN)*(1-remaining);
    }
    const steerX = (desiredVx-rc.vx)*steerGain;
    const steerY = (desiredVy-rc.vy)*steerGain;
    const jitterAng = Math.sin(tSec*JITTER_HZ_SCALE + rc.idx*1.7) * rc.rng.range(0.5,1.0);
    const jitterMag = rc.weight*3.2;
    const [rfx,rfy] = repel.get(rc);
    const fx = rc.weight*steerX + Math.cos(jitterAng)*jitterMag + rfx;
    const fy = rc.weight*steerY + Math.sin(jitterAng)*jitterMag + rfy;
    rc.vx += fx*DT/rc.weight;
    rc.vy += fy*DT/rc.weight;
    rc.vx *= Math.pow(0.996,DT); rc.vy *= Math.pow(0.996,DT);
  }

  // integrate + wall collisions
  for (const rc of active){
    rc.x += rc.vx*DT; rc.y += rc.vy*DT;
    for (const [x1,y1,x2,y2] of walls){
      const collisionPad=geo.racerRadius+geo.wallThickness/2;
      if(rc.x<Math.min(x1,x2)-collisionPad || rc.x>Math.max(x1,x2)+collisionPad ||
         rc.y<Math.min(y1,y2)-collisionPad || rc.y>Math.max(y1,y2)+collisionPad) continue;
      const wdx=x2-x1, wdy=y2-y1;
      const len2 = wdx*wdx+wdy*wdy || 1;
      let t = ((rc.x-x1)*wdx + (rc.y-y1)*wdy)/len2;
      t = Math.max(0, Math.min(1, t));
      const px = x1+t*wdx, py = y1+t*wdy;
      const dx = rc.x-px, dy = rc.y-py;
      const d = Math.hypot(dx,dy);
      const minD = geo.racerRadius + geo.wallThickness/2;
      if (d < minD && d>0.0001){
        const nx=dx/d, ny=dy/d;
        const overlap = minD-d;
        rc.x += nx*overlap; rc.y += ny*overlap;
        const vn = rc.vx*nx+rc.vy*ny;
        if (vn<0){
          rc.vx -= (1+0.42)*vn*nx;
          rc.vy -= (1+0.42)*vn*ny;
          const tangential = -rc.vx*ny+rc.vy*nx;
          rc.angularVel += tangential*0.012;
          registerImpact(race,rc,tSec,px,py,nx,ny,Math.abs(vn),"wall");
          if(race.battle && step<rc.flyingUntil && -vn>MAX_SPEED*BATTLE_WALL_KILL_SPEED) battleEliminate(race,rc,"impact");
        }
      }
    }
  }
  // racer-racer collisions
  for(let a=0;a<active.length;a++) for(let b=a+1;b<active.length;b++){
    const ra=active[a], rb=active[b];
    const dx=rb.x-ra.x, dy=rb.y-ra.y;
    const d=Math.hypot(dx,dy);
    const minD = geo.racerRadius*2*0.92;
    if (d<minD && d>0.0001){
      const nx=dx/d, ny=dy/d;
      const overlap=(minD-d)/2;
      ra.x-=nx*overlap; ra.y-=ny*overlap; rb.x+=nx*overlap; rb.y+=ny*overlap;
      const rvx=rb.vx-ra.vx, rvy=rb.vy-ra.vy;
      const velAlongNormal = rvx*nx+rvy*ny;
      if (velAlongNormal<0){
        const e=0.92;
        const jImp = -(1+e)*velAlongNormal / (1/ra.weight+1/rb.weight);
        const ix=jImp*nx, iy=jImp*ny;
        ra.vx-=ix/ra.weight; ra.vy-=iy/ra.weight;
        rb.vx+=ix/rb.weight; rb.vy+=iy/rb.weight;
        const impulse = Math.abs(jImp);
        ra.angularVel -= impulse*0.01/ra.weight;
        rb.angularVel += impulse*0.01/rb.weight;
        registerImpact(race,ra,tSec,(ra.x+rb.x)/2,(ra.y+rb.y)/2,-nx,-ny,Math.abs(velAlongNormal),"racer",rb);
        if(race.battle && impulse>15 && ra.active && rb.active) battleStrike(race,ra,rb,nx,ny,MAX_SPEED);
        if (impulse>1.5){
          const until = step+RECOVERY_STEPS;
          ra.recoveryUntil=Math.max(ra.recoveryUntil,until);
          rb.recoveryUntil=Math.max(rb.recoveryUntil,until);
        }
      }
    }
  }

  for (const rc of active){
    rc.angle += rc.angularVel*DT;
    rc.angularVel *= 0.94;
  }
  recordFinishCrossings(race,active,previousY,geo.racerRadius,geo.topBorder+race.rows*geo.cell+geo.finishDepth*.45);
  if(race.battle) battleAfterStep(race,tSec);

  // stuck / progress-stall recovery
  if (step % STUCK_CHECK_STEPS === 0){
    for (const rc of racers){
      if (!rc.active) continue;
      const prev = rc.stuckCheckPos;
      rc.stuckCheckPos = [rc.x, rc.y];
      if (!prev) continue;
      const moved = Math.hypot(rc.x-prev[0], rc.y-prev[1]);
      if (moved < geo.racerRadius*0.7) rc.stuckCounter++; else rc.stuckCounter=0;
      if (rc.stuckCounter>=3){
        const [tx,ty]=rc.target;
        const dx=tx-rc.x, dy=ty-rc.y, dd=Math.hypot(dx,dy)||1;
        const nudge = MAX_SPEED*rc.weight*0.9;
        rc.vx += dx/dd*nudge/rc.weight; rc.vy += dy/dd*nudge/rc.weight;
        rc.recoveryUntil=0; rc.stuckCounter=0;
      }
    }
  }
  if (step % PROGRESS_CHECK_STEPS === 0){
    for (const rc of racers){
      if (!rc.active) continue;
      const [r,c]=rc.lastCell;
      const curDist = race.distField[r][c];
      if (curDist==null) continue;
      const prevDist = rc.progressLastDist;
      rc.progressLastDist = curDist;
      if (prevDist!=null && curDist>=prevDist) rc.progressStall++; else rc.progressStall=0;
      if (rc.progressStall>=2){
        const [tx,ty]=rc.target;
        const dx=tx-rc.x, dy=ty-rc.y, dd=Math.hypot(dx,dy)||1;
        const ndx=dx/dd, ndy=dy/dd;
        const side = rc.rng.random()<0.5?-1:1;
        const sdx=-ndy*side, sdy=ndx*side;
        const nudge = MAX_SPEED*rc.weight*1.4;
        rc.vx += (ndx*0.6+sdx*0.7)*nudge/rc.weight;
        rc.vy += (ndy*0.6+sdy*0.7)*nudge/rc.weight;
        rc.recoveryUntil=0; rc.progressStall=0;
      }
    }
  }
  recordTrails(race);
  const contenders=racers.filter(r=>r.active), pool=contenders.length?contenders:racers;
  const selected=racers[race.youIdx];
  const focus=(race.complete&&race.winner) || (race.followYou&&selected?.active&&selected) ||
    pool.reduce((best,r)=>race.distField[r.lastCell[0]][r.lastCell[1]]<race.distField[best.lastCell[0]][best.lastCell[1]]?r:best,pool[0]);
  updateRaceCamera(race,focus.y,geo.imgH);
}

/* =========================================================================
   Rendering
   ========================================================================= */
function drawMazeBackground(ctx, race){
  const {geo, walls, cols, rows} = race;
  const palette=MAZE_ARENAS.find(arena=>arena.id===race.arenaKind)||MAZE_ARENAS[0];
  const accent=palette.accent;
  const gradient=ctx.createLinearGradient(0,0,geo.w,geo.imgH);
  gradient.addColorStop(0,"#1c2738"); gradient.addColorStop(1,"#101824");
  ctx.fillStyle = gradient;
  ctx.fillRect(0,0,geo.w,geo.imgH);
  // Low-contrast floor panels make the route readable without imitating walls.
  for(let r=0;r<rows;r++) for(let c=0;c<cols;c++){
    ctx.fillStyle=(r+c)%2?"rgba(255,255,255,.018)":"rgba(255,255,255,.035)";
    ctx.fillRect(geo.cellLeft(c)+5,geo.cellTop(r)+5,geo.cell-10,geo.cell-10);
    const [x,y]=geo.cellCenter(r,c);
    ctx.beginPath(); ctx.arc(x,y,2.1,0,Math.PI*2); ctx.fillStyle="rgba(181,205,230,.18)"; ctx.fill();
  }
  ctx.save(); ctx.strokeStyle=accent; ctx.lineWidth=2.5; ctx.setLineDash([6,8]);
  for(const [r,c] of race.spawnCells){
    const [x,y]=geo.cellCenter(r,c); ctx.beginPath(); ctx.arc(x,y,geo.racerRadius*1.18,0,Math.PI*2); ctx.stroke();
  }
  ctx.restore();
  ctx.lineCap="round"; ctx.lineJoin="round";
  const path=()=>{ctx.beginPath();for(const [x1,y1,x2,y2] of walls){ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);}};
  ctx.save(); ctx.translate(0,geo.wallThickness*.35); ctx.strokeStyle="rgba(0,0,0,.45)";ctx.lineWidth=geo.wallThickness*1.5;path();ctx.stroke();ctx.restore();
  ctx.strokeStyle="#5c7088";ctx.lineWidth=geo.wallThickness;path();ctx.stroke();
  ctx.save();ctx.translate(0,-geo.wallThickness*.14);ctx.strokeStyle="#97a9bc";ctx.globalAlpha=.55;ctx.lineWidth=geo.wallThickness*.36;path();ctx.stroke();ctx.restore();
  ctx.strokeStyle=accent;ctx.globalAlpha=.55;ctx.lineWidth=geo.wallThickness*.24;path();ctx.stroke();ctx.globalAlpha=1;
  const zy0=geo.topBorder+rows*geo.cell;
  drawFinishLine(ctx,geo.borderW,geo.w-geo.borderW,zy0+geo.finishDepth*.45,geo.cell/7,accent);
  ctx.fillStyle=accent;ctx.textAlign="center";ctx.textBaseline="middle";
  ctx.font=`700 ${Math.round(geo.cell*.22)}px system-ui,sans-serif`;
  ctx.fillText("FINISH",geo.w/2,zy0+geo.finishDepth*.77);
}

function drawFinishLine(ctx,left,right,y,tile,accent){
  ctx.save(); ctx.fillStyle=accent; ctx.globalAlpha=.12;
  ctx.fillRect(left,y-tile*3,right-left,tile*6); ctx.globalAlpha=1;
  for(let row=0;row<2;row++) for(let x=left,i=0;x<right;x+=tile,i++){
    ctx.fillStyle=(i+row)%2?"#152131":"#e9f8ff";
    ctx.fillRect(x,y-tile+row*tile,Math.min(tile,right-x),tile);
  }
  ctx.restore();
}

function drawRace(ctx, race, offscreen, tSec, youIdx){
  const {geo} = race;
  const viewportH=race.viewportH||geo.imgH,view=beginTrackFrame(ctx,race,offscreen);
  drawTrails(ctx,race,geo.racerRadius,youIdx,view);
  drawImpacts(ctx,race,geo.racerRadius,tSec,view);
  for (const rc of race.racers){
    if (!rc.active && !rc.finished) continue;
    drawTrackRacer(ctx,race,rc,geo.racerRadius,youIdx,tSec,view);
  }
  ctx.restore();
  drawSelectedRacerIndicator(ctx,race,youIdx,geo.w,viewportH,view.y,geo.racerRadius,view);
}

/* =========================================================================
   Drop mode — gravity + staggered peg field + spinning blades. Ported from
   simulate_drop / _build_drop_pegs / _drop_peg_keep. Racer bodies are
   treated as circles (same simplification as Race mode) colliding with
   circular pegs and rotating blade segments.
   ========================================================================= */
const DROP_CANDY_COLORS = [
  [255,105,180],[70,220,90],[60,220,235],[255,220,40],[255,140,30],[185,90,240],
];
const DROP_OBSTACLE_COLORS = [[255,140,30],[255,255,255],[185,90,240]];
const DROP_ARENAS = [
  {id:"classic_plinko",name:"Skyfall Plinko",description:"A classic peg field with two spinning surprises.",accent:"#57d9ff",icon:"⠿"},
  {id:"chevron_funnel",name:"Golden Funnel",description:"Wide gates gather the field into close races.",accent:"#ffc368",icon:"▽"},
  {id:"blade_storm",name:"Blade Storm",description:"Four rotating gates. Every hit changes the lead.",accent:"#ff8e99",icon:"✳"},
  {id:"narrows_chute",name:"Mint Narrows",description:"Tapered sidewalls lead to a clear final sprint.",accent:"#53e1b7",icon:"⋈"},
  {id:"split_cascade",name:"Split Cascade",description:"Alternating side channels and three spinning gates.",accent:"#51dfd3",icon:"⑂"},
  {id:"orbit_run",name:"Orbit Run",description:"Open chambers around three orbital spinners.",accent:"#b89aff",icon:"◎"},
  {id:"diamond_drift",name:"Diamond Drift",description:"Weaving peg corridors and two central rotors.",accent:"#9bddff",icon:"◇",isNew:true},
  {id:"pinwheel_pass",name:"Pinwheel Pass",description:"Five offset rotors trade the lead side to side.",accent:"#ffb58b",icon:"✾",isNew:true},
];
const DROP_ARENA_SPINNERS = {
  classic_plinko: [[0.34,0.55],[0.63,0.55]],
  chevron_funnel: [[0.50,0.30]],
  blade_storm: [[0.20,0.50],[0.42,0.42],[0.64,0.50],[0.86,0.42]],
  narrows_chute: [[0.55,0.34]],
  split_cascade: [[0.30,0.34],[0.58,0.34],[0.82,0.30]],
  orbit_run: [[0.25,0.42],[0.50,0.48],[0.75,0.42]],
  diamond_drift:[[.29,.36],[.65,.34]],
  // Optional third coordinate moves only the new rotors across the track.
  pinwheel_pass:[[.18,.28,.30],[.34,.32,.68],[.50,.28,.32],[.66,.32,.68],[.82,.28,.30]],
};
// Full staggered peg gates between rotor chambers close the direct side
// bypass. These change real geometry; gravity and clock stay untouched.
const DROP_ARENA_GATES = {
  classic_plinko:[], chevron_funnel:[.18,.76],
  blade_storm:[.08,.32,.54,.76], narrows_chute:[.20,.80],
  split_cascade:[.12,.44,.70], orbit_run:[.12,.37,.62,.88],
  diamond_drift:[.12,.44,.77,.92],pinwheel_pass:[.08,.25,.42,.59,.75,.92],
};
const DROP_GRAVITY = 1600;
const DROP_SUBSTEPS = 2;
const DROP_PEG_E = 0.88, DROP_RACER_E = 0.85, DROP_WALL_E = 0.8;

function dropPegKeep(kind, rowI, x, cx, trackW, colSpacing, progress){
  if (kind==="classic_plinko") return true;
  if (kind==="blade_storm") return rowI%2===0;
  if (kind==="chevron_funnel"){
    const bandPeriod=8, phase=(rowI%bandPeriod)/bandPeriod;
    const triangle=1-Math.abs(1-2*phase);
    return Math.abs(x-cx) > trackW*(0.06+0.40*triangle);
  }
  if (kind==="narrows_chute"){
    if (progress>0.85) return false;
    const wallDist = trackW*(0.46-0.26*Math.min(1,progress));
    return Math.abs(Math.abs(x-cx)-wallDist) < colSpacing*0.9;
  }
  if(kind==="split_cascade"){
    const phase=Math.floor(rowI/3)%2;
    return (rowI%2===0 && Math.abs(x-cx)<colSpacing*.42) ||
      (phase===0 ? x<cx-trackW*.26 : x>cx+trackW*.26);
  }
  if(kind==="orbit_run") return rowI%4===0 || (rowI%2===0 && Math.abs(x-cx)>trackW*.22);
  if(kind==='diamond_drift'){
    const phase=(rowI%10)/10,triangle=1-Math.abs(1-2*phase),center=cx+(triangle-.5)*trackW*.5;
    return Math.abs(x-center)>trackW*.18||rowI%5===4;
  }
  if(kind==='pinwheel_pass')return rowI%3===0||Math.abs(x-cx)>trackW*.32;
  return true;
}
function dropGateRows(kind,rowYs,topY,finishY,trackW,racerRadius,pegRadius){
  const clearance=pegRadius*1.8+racerRadius*2.5+pegRadius*.35;
  const safe=rowYs.map(y=>DROP_ARENA_SPINNERS[kind].every(([fraction,length])=>
    Math.abs(y-(topY+(finishY-topY)*fraction))>trackW*length/2+clearance));
  const pairs=[];
  for(let i=0;i<rowYs.length-1;i++) if(safe[i]&&safe[i+1]) pairs.push(i);
  const gates=new Map();
  for(const fraction of DROP_ARENA_GATES[kind]){
    const choices=pairs.filter(i=>!gates.has(i)&&!gates.has(i+1));
    if(!choices.length) break;
    const target=topY+(finishY-topY)*fraction;
    const start=choices.reduce((best,i)=>Math.abs((rowYs[i]+rowYs[i+1])/2-target)<
      Math.abs((rowYs[best]+rowYs[best+1])/2-target)?i:best);
    gates.set(start,0);gates.set(start+1,1);
  }
  return gates;
}
function buildDropPegs(kind, rng, left, right, topY, finishY, h, racerRadius, pegRadius){
  const trackW = right-left, cx=(left+right)/2;
  const rowSpacing = racerRadius*5.5, edgeOffset=racerRadius*.35;
  // Edge pegs attach to the rail, so they deflect inward instead of
  // creating an undersized slot that can wedge a falling body.
  const columns=Math.ceil((trackW-2*edgeOffset)/(racerRadius*5))+1;
  const colSpacing=(trackW-2*edgeOffset)/(columns-1);
  const yStart = topY+h*0.24, yEnd = finishY-h*0.14;
  const pegs = [];
  const rowYs=Array.from({length:Math.max(0,Math.ceil((yEnd-yStart)/rowSpacing))},(_,i)=>yStart+i*rowSpacing);
  const gates=dropGateRows(kind,rowYs,topY,finishY,trackW,racerRadius,pegRadius);
  const baseX=left+edgeOffset;
  for(let rowI=0;rowI<rowYs.length;rowI++){
    const y=rowYs[rowI];
    const progress = yEnd<=yStart ? 0 : (y-yStart)/(yEnd-yStart);
    const sparse=kind==="blade_storm"||kind==="orbit_run";
    const phase=gates.has(rowI)?gates.get(rowI):(sparse?Math.floor(rowI/2):rowI)%2;
    let x = baseX+phase*colSpacing/2;
    while (x <= right-edgeOffset+1e-6){
      if (gates.has(rowI)||dropPegKeep(kind,rowI,x,cx,trackW,colSpacing,progress)){
        const peg={
          x: x+rng.range(-pegRadius*0.35,pegRadius*0.35),
          y: y+rng.range(-pegRadius*0.35,pegRadius*0.35),
          color: DROP_OBSTACLE_COLORS[pegs.length%DROP_OBSTACLE_COLORS.length],
        };
        const clearance=pegRadius*1.8+racerRadius*2.5;
        if(DROP_ARENA_SPINNERS[kind].every(([frac,len,xFrac])=>Math.hypot(peg.x-(xFrac===undefined?cx:left+trackW*xFrac),peg.y-(topY+(finishY-topY)*frac))>=trackW*len/2+clearance)) pegs.push(peg);
      }
      x += colSpacing;
    }
  }
  return pegs;
}
function buildDrop(seed, roster, arenaKind="classic_plinko"){
  if(!DROP_ARENA_SPINNERS[arenaKind]) arenaKind="classic_plinko";
  const rng = makeRng(seed);
  const n = roster.length;
  const stageW = 560;
  const left = stageW*0.06, right = stageW-stageW*0.06;
  const trackW = right-left;
  const racerRadius = trackW*0.042;
  const pegRadius = racerRadius*0.5;
  const h = 900;
  const topY = h*0.16;
  const trackH = h*3.4;
  const finishY = topY+trackH;

  const pegRng = makeRng((seed*40503+7)>>>0);
  const pegs = buildDropPegs(arenaKind, pegRng, left, right, topY, finishY, h, racerRadius, pegRadius);
  const blades = (DROP_ARENA_SPINNERS[arenaKind]||[]).map(([frac,lenFrac,xFrac],bi)=>({
    x:xFrac===undefined?(left+right)/2:left+trackW*xFrac, y: topY+trackH*frac, len: trackW*lenFrac,
    angle:0, angularVel: (bi%2===0?1:-1)*pegRng.range(1.4,2.2),
    color: DROP_OBSTACLE_COLORS[bi%DROP_OBSTACLE_COLORS.length],
  }));

  const spacing = trackW/(n+1);
  const racers = roster.map((r,i)=>({
    ...r, idx:i,
    x: left+spacing*(i+1)+rng.range(-8,8), y: topY+rng.range(-6,6),
    vx:0, vy:0, angle: rng.range(-0.3,0.3), angularVel:0,
    finished:false, active:true, finishStep:null, obstacleContacts:new Set(),
  }));

  return {
    seed, arenaKind, left, right, trackW, racerRadius, pegRadius, topY, trackH, finishY,
    pegs, blades, racers, step:0, winner:null, finishedCount:0, finishOrder:[], finishTarget:1, complete:false, bumps:[],
    stageW, worldH: finishY + h*0.15, cameraY:0, viewportH:820, followYou:false,
  };
}
function stepDrop(drop, tSec){
  if(drop.complete) return;
  captureRenderState(drop,tSec);
  drop.step++;
  const {racers, pegs, blades, left, right, racerRadius, pegRadius, finishY} = drop;
  const active=racers.filter(r=>r.active), previousY=new Map(active.map(r=>[r,r.y]));
  // Free fall covers ~0.8 of the peg contact distance per 120 Hz step;
  // substeps halve that so fast bodies cannot squeeze past pegs or blades.
  for (let sub=0;sub<DROP_SUBSTEPS;sub++){
  const h=DT/DROP_SUBSTEPS;
  for (const b of blades) b.angle += b.angularVel*h;

  for (const rc of racers){
    if (!rc.active) continue;
    rc.vy += DROP_GRAVITY*h;
    rc.vx *= Math.pow(0.999,h); rc.vy *= Math.pow(0.999,h);
    rc.x += rc.vx*h; rc.y += rc.vy*h;

    if (rc.x-racerRadius < left){
      registerImpact(drop,rc,tSec,left,rc.y,1,0,Math.max(0,-rc.vx),"wall");
      rc.x=left+racerRadius; rc.vx=Math.abs(rc.vx)*DROP_WALL_E;
    }
    if (rc.x+racerRadius > right){
      registerImpact(drop,rc,tSec,right,rc.y,-1,0,Math.max(0,rc.vx),"wall");
      rc.x=right-racerRadius; rc.vx=-Math.abs(rc.vx)*DROP_WALL_E;
    }

    for (const p of pegs){
      const dx=rc.x-p.x, dy=rc.y-p.y, d=Math.hypot(dx,dy);
      const minD = racerRadius+pegRadius;
      if (d<minD && d>0.0001){
        const nx=dx/d, ny=dy/d;
        rc.x += nx*(minD-d); rc.y += ny*(minD-d);
        const vn = rc.vx*nx+rc.vy*ny;
        if (vn<0){
          rc.vx -= (1+DROP_PEG_E)*vn*nx;
          rc.vy -= (1+DROP_PEG_E)*vn*ny;
          rc.angularVel += (-rc.vx*ny+rc.vy*nx)*0.01;
          if(Math.abs(vn)>40) rc.obstacleContacts.add(p);
          registerImpact(drop,rc,tSec,p.x+nx*pegRadius,p.y+ny*pegRadius,nx,ny,Math.abs(vn),"peg");
        }
      }
    }
    for (const b of blades){
      const hx=Math.cos(b.angle)*b.len/2, hy=Math.sin(b.angle)*b.len/2;
      const x1=b.x-hx,y1=b.y-hy,x2=b.x+hx,y2=b.y+hy;
      const wdx=x2-x1, wdy=y2-y1, len2=wdx*wdx+wdy*wdy||1;
      let t=((rc.x-x1)*wdx+(rc.y-y1)*wdy)/len2; t=Math.max(0,Math.min(1,t));
      const px=x1+t*wdx, py=y1+t*wdy;
      const dx=rc.x-px, dy=rc.y-py, d=Math.hypot(dx,dy);
      const minD = racerRadius+pegRadius*0.8;
      if (d<minD && d>0.0001){
        const nx=dx/d, ny=dy/d;
        rc.x += nx*(minD-d); rc.y += ny*(minD-d);
        // A kinematic blade transfers its contact-point velocity.
        const bladeVx=-b.angularVel*(py-b.y), bladeVy=b.angularVel*(px-b.x);
        const vn = Math.min(0, (rc.vx-bladeVx)*nx+(rc.vy-bladeVy)*ny);
        rc.vx -= (1+DROP_PEG_E)*vn*nx;
        rc.vy -= (1+DROP_PEG_E)*vn*ny;
        if(Math.abs(vn)>40) rc.obstacleContacts.add(b);
        if(vn<0) rc.angularVel += 6;
        registerImpact(drop,rc,tSec,px,py,nx,ny,Math.abs(vn),"blade");
      }
    }
  }
  for (let a=0;a<racers.length;a++) for (let b2=a+1;b2<racers.length;b2++){
    const ra=racers[a], rb=racers[b2];
    if (!ra.active||!rb.active) continue;
    const dx=rb.x-ra.x, dy=rb.y-ra.y, d=Math.hypot(dx,dy);
    const minD = racerRadius*2*0.92;
    if (d<minD && d>0.0001){
      const nx=dx/d, ny=dy/d, overlap=(minD-d)/2;
      ra.x-=nx*overlap; ra.y-=ny*overlap; rb.x+=nx*overlap; rb.y+=ny*overlap;
      const rvx=rb.vx-ra.vx, rvy=rb.vy-ra.vy, van=rvx*nx+rvy*ny;
      if (van<0){
        const jImp=-(1+DROP_RACER_E)*van/(1/ra.weight+1/rb.weight);
        const ix=jImp*nx, iy=jImp*ny;
        ra.vx-=ix/ra.weight; ra.vy-=iy/ra.weight;
        rb.vx+=ix/rb.weight; rb.vy+=iy/rb.weight;
        registerImpact(drop,ra,tSec,(ra.x+rb.x)/2,(ra.y+rb.y)/2,-nx,-ny,Math.abs(van),"racer",rb);
      }
    }
  }
  }
  for (const rc of racers){
    if(!rc.active) continue;
    rc.angle += rc.angularVel*DT; rc.angularVel *= 0.95;
  }
  recordFinishCrossings(drop,active,previousY,racerRadius,finishY);
  const activeR = racers.filter(r=>r.active);
  const pool = activeR.length ? activeR : racers;
  const selected=racers[drop.youIdx];
  const followed=(drop.complete&&drop.winner) || (drop.followYou&&selected?.active&&selected);
  const focusY=followed ? followed.y : pool.reduce((m,r)=>Math.max(m,r.y),drop.topY);
  recordTrails(drop);
  updateRaceCamera(drop,focusY,drop.worldH);
}
function drawDropBackground(ctx, drop){
  const {stageW, worldH, left, right, pegs, finishY, pegRadius} = drop;
  const arena=DROP_ARENAS.find(arena=>arena.id===drop.arenaKind)||DROP_ARENAS[0];
  const accent=arena.accent;
  const grad = ctx.createLinearGradient(0,0,0,worldH);
  grad.addColorStop(0,"#17263c"); grad.addColorStop(1,"#0a1322");
  ctx.fillStyle=grad; ctx.fillRect(0,0,stageW,worldH);
  // Floor bands and quiet measuring marks help the player read vertical speed.
  for(let y=0;y<worldH;y+=180){
    ctx.fillStyle="rgba(255,255,255,.025)";ctx.fillRect(left,y,right-left,90);
    ctx.strokeStyle="rgba(171,203,229,.24)";ctx.lineWidth=2;ctx.beginPath();
    ctx.moveTo(left+10,y);ctx.lineTo(left+20,y);ctx.moveTo(right-20,y);ctx.lineTo(right-10,y);ctx.stroke();
  }
  ctx.save();ctx.strokeStyle=accent;ctx.globalAlpha=.13;ctx.lineWidth=1.5;ctx.setLineDash([5,12]);
  for(let i=1;i<4;i++){const x=left+(right-left)*i/4;ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,worldH);ctx.stroke();}
  ctx.restore();
  for(const blade of drop.blades){
    const r=blade.len/2;
    ctx.save();ctx.translate(blade.x,blade.y);
    ctx.beginPath();ctx.arc(0,0,r+pegRadius*2.5,0,Math.PI*2);
    ctx.fillStyle=accent;ctx.globalAlpha=.04;ctx.fill();ctx.globalAlpha=.18;ctx.strokeStyle=accent;ctx.lineWidth=2;ctx.stroke();ctx.restore();
  }
  ctx.strokeStyle="#384d66";ctx.lineWidth=10;
  ctx.beginPath();ctx.moveTo(left,0);ctx.lineTo(left,worldH);ctx.moveTo(right,0);ctx.lineTo(right,worldH);ctx.stroke();
  ctx.strokeStyle=accent;ctx.lineWidth=3;ctx.stroke();
  for (const p of pegs){
    ctx.beginPath();ctx.arc(p.x,p.y+4,pegRadius+2,0,Math.PI*2);ctx.fillStyle="rgba(0,0,0,.35)";ctx.fill();
    ctx.beginPath(); ctx.arc(p.x,p.y,pegRadius,0,Math.PI*2);
    ctx.fillStyle="#354d68"; ctx.fill();
    ctx.strokeStyle=accent; ctx.lineWidth=2.5; ctx.stroke();
    ctx.beginPath();ctx.arc(p.x-pegRadius*.2,p.y-pegRadius*.2,pegRadius*.23,0,Math.PI*2);ctx.fillStyle="#e0f5ff";ctx.fill();
  }
  ctx.fillStyle=accent;ctx.font="600 11px system-ui,sans-serif";ctx.textAlign="center";
  ctx.fillText("DROP ZONE",stageW/2,drop.topY-45);
  for(const racer of drop.racers){
    ctx.beginPath();ctx.arc(racer.x,racer.y,drop.racerRadius*1.15,0,Math.PI*2);
    ctx.strokeStyle="rgba(213,238,255,.24)";ctx.lineWidth=1.5;ctx.stroke();
  }
  drawFinishLine(ctx,left,right,finishY,16,accent);
  ctx.fillStyle=accent; ctx.font="700 16px system-ui,sans-serif"; ctx.textAlign="center";
  ctx.fillText("FINISH", (left+right)/2, finishY+46);
}
function drawDrop(ctx, drop, offscreen, tSec, youIdx){
  const {stageW, viewportH} = drop,view=beginTrackFrame(ctx,drop,offscreen);
  drawTrails(ctx,drop,drop.racerRadius,youIdx,view);
  const arena=DROP_ARENAS.find(arena=>arena.id===drop.arenaKind)||DROP_ARENAS[0];
  for (const b of drop.blades){
    if(!trackVisible(b.x,b.y,view,b.len/2+drop.pegRadius*2))continue;
    const angle=(b.previousAngle??b.angle)+(b.angle-(b.previousAngle??b.angle))*renderFraction(drop);
    const hx=Math.cos(angle)*b.len/2, hy=Math.sin(angle)*b.len/2;
    ctx.strokeStyle="#07101c"; ctx.lineWidth=drop.pegRadius*2.3; ctx.lineCap="round";
    ctx.beginPath(); ctx.moveTo(b.x-hx,b.y-hy); ctx.lineTo(b.x+hx,b.y+hy); ctx.stroke();
    ctx.strokeStyle=arena.accent;ctx.lineWidth=drop.pegRadius*1.6;ctx.stroke();
    ctx.strokeStyle="rgba(255,255,255,.7)";ctx.lineWidth=2;ctx.stroke();
    ctx.beginPath(); ctx.arc(b.x,b.y,drop.pegRadius*1.05,0,Math.PI*2); ctx.fillStyle="#e5f5ff"; ctx.fill();
    ctx.beginPath();ctx.arc(b.x,b.y,drop.pegRadius*.45,0,Math.PI*2);ctx.fillStyle="#24374f";ctx.fill();
  }
  drawImpacts(ctx,drop,drop.racerRadius,tSec,view);
  for (const rc of drop.racers){
    drawTrackRacer(ctx,drop,rc,drop.racerRadius,youIdx,tSec,view);
  }
  ctx.restore();
  drawSelectedRacerIndicator(ctx,drop,youIdx,stageW,viewportH,view.y,drop.racerRadius,view);
}

/* =========================================================================
   Battle mode — the maze race plus weapon pickups, knockback throws and a
   storm descending from the top. Ported from simulate_battle in race_sim.py:
   an armed racer that bumps an unarmed one throws it; a thrown racer that
   slams a wall while still flying is out; time in the storm without
   shortening the escape route is fatal. First finisher or last racer
   standing wins.
   ========================================================================= */
const BATTLE_MAX_SECONDS=40, BATTLE_SHRINK_START=.15, BATTLE_SHRINK_END=.85;
const BATTLE_STORM_KILL_STEPS=Math.round(2.5*PHYSICS_HZ), BATTLE_STORM_MAX_STEPS=Math.round(8*PHYSICS_HZ);
const BATTLE_FLYING_STEPS=Math.round(.5*PHYSICS_HZ), BATTLE_DECISION_STEPS=Math.round(.25*PHYSICS_HZ);
// The wall-kill speed is tuned so ~17% of racers are knocked out, matching
// the video pipeline (~16%); a thrown racer leaves at 2.4x cruising speed.
const BATTLE_KNOCKBACK_SPEED=2.4, BATTLE_WALL_KILL_SPEED=1.9;

// Every horizontal run of open cells gets a way down and the bottom row
// joins the finish, so no cell's finish route climbs back into the storm.
function openDownhillRoutes(openRight, openDown, cols, rows, finishCol, rng){
  for(let r=0;r<rows-1;r++){
    let run=[];
    for(let c=0;c<cols;c++){
      run.push(c);
      if(c===cols-1 || !openRight[r][c]){
        if(!run.some(x=>openDown[r][x])) openDown[r][run[rng.int(run.length)]]=true;
        run=[];
      }
    }
  }
  for(let c=0;c<cols-1;c++) openRight[rows-1][c]=true;
}
function cellDistances(race, sources){
  const {rows,cols,openRight,openDown}=race;
  const dist=Array.from({length:rows},()=>new Array(cols).fill(null)), q=[];
  for(const [r,c] of sources){ if(dist[r][c]===null){dist[r][c]=0;q.push([r,c]);} }
  for(let qi=0;qi<q.length;qi++){
    const [r,c]=q[qi];
    for(const [nr,nc] of openNeighbors(r,c,openRight,openDown,cols,rows))
      if(dist[nr][nc]===null){dist[nr][nc]=dist[r][c]+1;q.push([nr,nc]);}
  }
  return dist;
}
function buildBattle(seed, roster, arenaSize, arenaKind="classic"){
  const race=buildRace(seed,roster,arenaSize,arenaKind,true);
  const {geo,rows,cols}=race, rng=makeRng((seed^0x91e10d)>>>0);
  const spawn=new Set(race.spawnCells.map(([r,c])=>r+","+c));
  const candidates=[];
  for(let r=1;r<rows-1;r++) for(let c=0;c<cols;c++)
    if(!spawn.has(r+","+c) && openNeighbors(r,c,race.openRight,race.openDown,cols,rows).length>=2) candidates.push([r,c]);
  for(let i=candidates.length-1;i>0;i--){const j=rng.int(i+1);[candidates[i],candidates[j]]=[candidates[j],candidates[i]];}
  const want=Math.max(2,Math.floor(roster.length/2)), minSep=Math.max(2,Math.floor((cols+rows)/6)), chosen=[];
  for(const cell of candidates){
    if(chosen.every(([r,c])=>Math.abs(r-cell[0])+Math.abs(c-cell[1])>=minSep)) chosen.push(cell);
    if(chosen.length>=want) break;
  }
  race.battle={
    maxSeconds:BATTLE_MAX_SECONDS, startY:geo.topBorder, endY:geo.topBorder+(rows-2)*geo.cell,
    pickups:chosen.map(([r,c])=>{const [x,y]=geo.cellCenter(r,c);return {r,c,x,y,taken:false,field:cellDistances(race,[[r,c]])};}),
    escape:new Map(), eliminations:[],
  };
  for(const rc of race.racers) Object.assign(rc,{armed:false,eliminated:false,flyingUntil:0,stormTotal:0,stormStall:0,stormBest:null,stormClock:0});
  return race;
}
function battleStormY(race,tSec){
  const b=race.battle, start=b.maxSeconds*BATTLE_SHRINK_START, end=b.maxSeconds*BATTLE_SHRINK_END;
  return b.startY+(b.endY-b.startY)*motionClamp((tSec-start)/(end-start),0,1);
}
function battleEscapeField(race,stormY){
  const {geo,rows,cols}=race;
  const first=motionClamp(Math.ceil((stormY+geo.racerRadius-geo.topBorder)/geo.cell),0,rows-1);
  if(!race.battle.escape.has(first)){
    const sources=[];for(let r=first;r<rows;r++)for(let c=0;c<cols;c++)sources.push([r,c]);
    race.battle.escape.set(first,cellDistances(race,sources));
  }
  return race.battle.escape.get(first);
}
function battleStepToward(race,rc,field){
  const [r,c]=rc.lastCell, options=openNeighbors(r,c,race.openRight,race.openDown,race.cols,race.rows);
  if(!options.length||field[r][c]===0) return null;
  const score=([nr,nc])=>(field[nr][nc]??1e9)*1000+race.distField[nr][nc];
  const best=options.reduce((a,b)=>score(b)<score(a)?b:a);
  return race.geo.cellCenter(...best);
}
function battleRetarget(race,rc,tSec){
  const {geo}=race, stormY=battleStormY(race,tSec);
  let target=null;
  // Survival first, then items, then fights; otherwise race for the finish.
  if(rc.y<stormY+geo.cell && stormY>race.battle.startY){
    target=battleStepToward(race,rc,battleEscapeField(race,stormY));
  }
  if(!target && !rc.armed){
    const pickup=race.battle.pickups.filter(p=>!p.taken&&p.y>stormY+geo.racerRadius)
      .map(p=>({p,d:Math.hypot(p.x-rc.x,p.y-rc.y)})).filter(e=>e.d<geo.cell*6).sort((a,b)=>a.d-b.d)[0];
    if(pickup) target=battleStepToward(race,rc,pickup.p.field);
    if(!target){
      const threat=race.racers.filter(o=>o!==rc&&o.active&&o.armed).map(o=>({o,d:Math.hypot(o.x-rc.x,o.y-rc.y)}))
        .filter(e=>e.d<geo.cell*4).sort((a,b)=>a.d-b.d)[0];
      if(threat){
        const options=openNeighbors(...rc.lastCell,race.openRight,race.openDown,race.cols,race.rows);
        const away=options.map(cell=>geo.cellCenter(...cell)).sort((a,b)=>
          Math.hypot(b[0]-threat.o.x,b[1]-threat.o.y)-Math.hypot(a[0]-threat.o.x,a[1]-threat.o.y))[0];
        if(away) target=away;
      }
    }
  } else if(!target && rc.armed){
    const prey=race.racers.filter(o=>o!==rc&&o.active).map(o=>({o,d:Math.hypot(o.x-rc.x,o.y-rc.y)}))
      .filter(e=>e.d<geo.cell*6).sort((a,b)=>a.d-b.d)[0];
    if(prey) target=battleStepToward(race,rc,cellDistances(race,[prey.o.lastCell]));
  }
  if(target){rc.target=target;rc.battleTarget=true;}
  else if(rc.battleTarget){rc.battleTarget=false;race.recomputeTarget(rc);}
}
function battleThrow(race,victim,dx,dy,maxSpeed){
  victim.vx+=dx*maxSpeed*BATTLE_KNOCKBACK_SPEED; victim.vy+=dy*maxSpeed*BATTLE_KNOCKBACK_SPEED;
  victim.flyingUntil=race.step+BATTLE_FLYING_STEPS; victim.recoveryUntil=race.step+RECOVERY_STEPS;
}
function battleStrike(race,ra,rb,nx,ny,maxSpeed){
  // (nx, ny) points from ra to rb.
  if(ra.armed&&!rb.armed){ra.armed=false;battleThrow(race,rb,nx,ny,maxSpeed);}
  else if(rb.armed&&!ra.armed){rb.armed=false;battleThrow(race,ra,-nx,-ny,maxSpeed);}
  else if(ra.armed&&rb.armed){ra.armed=rb.armed=false;battleThrow(race,rb,nx,ny,maxSpeed);battleThrow(race,ra,-nx,-ny,maxSpeed);}
}
function battleEliminate(race,rc,reason){
  if(!rc.active||rc.finished) return;
  // Once only one racer is left the result is settled.
  if(!race.finishedCount && race.racers.filter(r=>r.active).length<=1) return;
  rc.active=false; rc.eliminated=true; rc.eliminationReason=reason; rc.eliminatedStep=race.step;
  race.battle.eliminations.push(rc.idx);
  registerImpact(race,rc,race.step*DT,rc.x,rc.y,0,-1,motionSpeedReference(race),"ko");
}
function battleAfterStep(race,tSec){
  const {geo}=race, stormY=battleStormY(race,tSec);
  for(const rc of race.racers){
    if(!rc.active) continue;
    if(!rc.armed){
      const pickup=race.battle.pickups.find(p=>!p.taken&&Math.hypot(p.x-rc.x,p.y-rc.y)<geo.racerRadius*1.3);
      if(pickup){pickup.taken=true;rc.armed=true;}
    }
    if(rc.y<stormY){
      rc.stormTotal++;
      const [r,c]=rc.lastCell, escape=battleEscapeField(race,stormY)[r][c];
      if(escape!==null&&(rc.stormBest===null||escape<rc.stormBest)){rc.stormBest=escape;rc.stormStall=0;}
      else rc.stormStall++;
      rc.stormClock=Math.max(rc.stormStall,rc.stormTotal-(BATTLE_STORM_MAX_STEPS-BATTLE_STORM_KILL_STEPS));
      if(rc.stormClock>=BATTLE_STORM_KILL_STEPS) battleEliminate(race,rc,"storm");
    } else {rc.stormTotal=rc.stormStall=rc.stormClock=0;rc.stormBest=null;}
  }
  const alive=race.racers.filter(r=>r.active);
  if(!race.complete && !race.finishedCount && alive.length===1){
    race.winner=alive[0]; race.winner.finishStep=race.step; race.complete=true; race.resultReason="last_standing";
  }
}
function drawBattleStar(ctx,x,y,r,color){
  ctx.save();ctx.beginPath();
  for(let i=0;i<10;i++){const a=-Math.PI/2+i*Math.PI/5,rad=i%2?r*.45:r;ctx.lineTo(x+Math.cos(a)*rad,y+Math.sin(a)*rad);}
  ctx.closePath();ctx.fillStyle=color;ctx.fill();ctx.lineWidth=Math.max(1.5,r*.18);ctx.strokeStyle="#3a2208";ctx.stroke();ctx.restore();
}
function drawBattle(ctx, race, offscreen, tSec, youIdx){
  const {geo}=race, viewportH=race.viewportH||geo.imgH, view=beginTrackFrame(ctx,race,offscreen);
  const stormY=battleStormY(race,tSec), stormOn=stormY>race.battle.startY+1;
  if(stormOn){
    ctx.save();
    ctx.fillStyle="rgba(214,48,62,.26)";ctx.fillRect(geo.borderW,geo.topBorder,geo.w-2*geo.borderW,stormY-geo.topBorder);
    ctx.strokeStyle="#ff6b6b";ctx.lineWidth=geo.wallThickness*.4;ctx.setLineDash([geo.cell*.18,geo.cell*.12]);
    ctx.beginPath();ctx.moveTo(geo.borderW,stormY);ctx.lineTo(geo.w-geo.borderW,stormY);ctx.stroke();
    ctx.fillStyle="#ffe3df";ctx.font=`700 ${Math.round(geo.cell*.17)}px system-ui,sans-serif`;ctx.textAlign="left";ctx.textBaseline="bottom";
    ctx.fillText("STORM · FIND A WAY DOWN",geo.borderW+geo.cell*.15,stormY-geo.cell*.08);
    ctx.restore();
  }
  for(const p of race.battle.pickups){
    if(p.taken||!trackVisible(p.x,p.y,view,geo.cell)) continue;
    const bob=race.reducedMotion?0:Math.sin(tSec*3+p.r)*geo.cell*.04;
    drawBattleStar(ctx,p.x,p.y+bob,geo.racerRadius*.62,"#ffb547");
  }
  drawTrails(ctx,race,geo.racerRadius,youIdx,view);
  drawImpacts(ctx,race,geo.racerRadius,tSec,view);
  for(const rc of race.racers){
    if(!rc.active&&!rc.finished) continue;
    drawTrackRacer(ctx,race,rc,geo.racerRadius,youIdx,tSec,view);
    const pose=renderPose(race,rc);
    if(rc.armed) drawBattleStar(ctx,pose.x+geo.racerRadius*.9,pose.y-geo.racerRadius*.9,geo.racerRadius*.34,"#ffb547");
    if(rc.stormClock>0){
      ctx.save();ctx.strokeStyle="#ff5a64";ctx.lineWidth=Math.max(2,geo.racerRadius*.14);ctx.beginPath();
      ctx.arc(pose.x,pose.y,geo.racerRadius*1.45,-Math.PI/2,-Math.PI/2+Math.PI*2*Math.min(1,rc.stormClock/BATTLE_STORM_KILL_STEPS));
      ctx.stroke();ctx.restore();
    }
  }
  ctx.restore();
  if(stormOn&&stormY<view.y){
    // The storm can sit far above the camera; keep its threat on screen.
    const band=Math.max(26,viewportH*.05), g=ctx.createLinearGradient(0,0,0,band);
    g.addColorStop(0,"rgba(214,48,62,.7)");g.addColorStop(1,"rgba(214,48,62,0)");
    ctx.fillStyle=g;ctx.fillRect(0,0,geo.w,band);
    const rowsAbove=Math.max(1,Math.round((view.y-stormY)/geo.cell));
    ctx.fillStyle="#fff1ee";ctx.font=`700 ${Math.max(13,geo.w*.02)}px system-ui,sans-serif`;ctx.textAlign="center";ctx.textBaseline="middle";
    ctx.fillText(`▲ STORM ${rowsAbove} ROW${rowsAbove===1?"":"S"} ABOVE`,geo.w/2,band*.42);
  }
  drawSelectedRacerIndicator(ctx,race,youIdx,geo.w,viewportH,view.y,geo.racerRadius,view);
}

/* =========================================================================
   App / UI wiring
   ========================================================================= */
