const $=id=>document.getElementById(id);
let project={title:"",genre:["drama","fantasy","mystery"],visual_style:"anime",formats:["short","long"],language:"es",audience:"general",premise:"",world_bible:{setting:"",era:"",rules:[],locations:[],factions:[],timeline:[],glossary:{},canon_constraints:[]},characters:[],episodes:[],seasons:[],version:2};
let current=1;
const guides={
anime:"Ilustración anime 2D original · líneas expresivas · cel shading · siluetas legibles · no copiar franquicias ni personajes existentes.",
"2d":"Animación 2D dibujada · contornos consistentes · fondos por capas · poses expresivas · movimiento claro.",
"3d":"Animación 3D estilizada · materiales coherentes · luz cinematográfica · modelos y proporciones consistentes.",
manhwa:"Narrativa visual tipo webtoon original · tinta limpia · ritmo de paneles · primeros planos emocionales · sin copiar obras existentes.",
comic:"Novela gráfica original · entintado firme · bloques de color · composición de viñetas · sin personajes protegidos.",
cinematic:"Animación cinematográfica estilizada · luz motivada · profundidad atmosférica · cobertura de cámara coherente.",
storybook:"Animación de cuento ilustrado · textura pictórica · paleta cálida · parallax suave · composición artesanal.",
mixed:"Medios mixtos con una dirección coherente por secuencia · transiciones justificadas por la historia."
};
function val(id){return $(id).value.trim()}
function slug(s){return String(s||"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,"").slice(0,48)}
function esc(s){return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function syncForm(){project.title=val("title");project.premise=val("premise");project.genre=val("genres").split(",").map(x=>x.trim()).filter(Boolean);project.visual_style=val("style");project.formats=val("formats").split(",");project.language=val("language")||"es";project.world_bible.setting=val("world");project.world_bible.canon_constraints=val("canon").split("\n").map(x=>x.trim()).filter(Boolean)}
function fillForm(){ $("title").value=project.title;$("premise").value=project.premise;$("genres").value=project.genre.join(",");$("style").value=project.visual_style;$("formats").value=project.formats.join(",");$("language").value=project.language;$("world").value=project.world_bible.setting;$("canon").value=(project.world_bible.canon_constraints||[]).join("\n");render()}
function download(name,data,type="application/json"){const blob=new Blob([typeof data==="string"?data:JSON.stringify(data,null,2)],{type});const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=name;a.click();URL.revokeObjectURL(a.href)}
function selected(){return project.episodes.find(e=>e.number===Number($("episodeSelect").value))}
function render(){
$("characters").innerHTML=project.characters.map(c=>'<div class="item"><strong>'+esc(c.name)+' <span class="pill">'+esc(c.id)+'</span></strong><div class="muted">'+esc(c.role)+' · '+esc(c.visual_description)+'</div></div>').join("")||'<p class="muted">Aún no hay personajes.</p>';
$("episodes").innerHTML=project.episodes.map(e=>'<div class="item"><strong>E'+e.number+' · '+esc(e.title)+'</strong><div class="muted">'+e.scenes.length+' escenas · '+esc(e.status)+'</div></div>').join("")||'<p class="muted">Aún no hay episodios.</p>';
$("episodeSelect").innerHTML=project.episodes.map(e=>'<option value="'+e.number+'">E'+e.number+' · '+esc(e.title)+'</option>').join("");
if(project.episodes.length&&!project.episodes.some(e=>e.number===current))current=project.episodes[0].number;
$("episodeSelect").value=String(current);renderScenes();
$("summary").textContent=project.title?project.title+"\n"+project.genre.join(" · ")+"\n"+project.visual_style+"\n"+project.characters.length+" personajes · "+project.episodes.length+" episodios":"Crea una serie para empezar.";
$("styleGuide").textContent=guides[project.visual_style]||guides.mixed;
}
function renderScenes(){const ep=selected();$("scenes").innerHTML=ep?ep.scenes.map(s=>'<div class="item"><strong>Escena '+s.number+' · '+esc(s.location)+'</strong><div class="muted">'+esc(s.action)+'<br>Personajes: '+esc(s.characters.join(", "))+'</div></div>').join("")||'<p class="muted">Este episodio aún no tiene escenas.</p>':'<p class="muted">Crea y selecciona un episodio primero.</p>'}
function save(){syncForm();localStorage.setItem("purffle-series-studio-v1",JSON.stringify(project));$("summary").textContent="Guardado en este dispositivo · "+new Date().toLocaleString()}
function addCharacter(){syncForm();const id=val("cid");if(!id||!val("cname"))return alert("Indica ID y nombre.");if(project.characters.some(c=>c.id===id))return alert("Ese ID ya existe.");project.characters.push({id,name:val("cname"),role:val("crole"),description:"",visual_description:val("cvisual"),voice_description:val("cvoice"),relationships:{},traits:[],continuity_notes:[]});["cid","cname","crole","cvisual","cvoice"].forEach(x=>$(x).value="");render()}
function addEpisode(){syncForm();const n=Number(val("episodeNo"));if(!n||project.episodes.some(e=>e.number===n))return alert("Número inválido o repetido.");if(!project.seasons.some(s=>s.number===Number(val("season"))))project.seasons.push({number:Number(val("season")),title:val("seasonTitle")||"Temporada "+val("season"),objective:val("seasonGoal"),synopsis:"",episode_numbers:[],planned_reveals:[],finale:""});const season=project.seasons.find(s=>s.number===Number(val("season")));season.episode_numbers.push(n);project.episodes.push({number:n,title:val("episodeTitle"),synopsis:val("synopsis"),status:"planned",short_video:null,long_video:null,scenes:[],cliffhanger:val("cliffhanger"),canon_facts:[]});current=n;render()}
function addScene(){const ep=selected();if(!ep)return alert("Crea primero un episodio.");const chars=val("sceneChars").split(",").map(x=>x.trim()).filter(Boolean);const dialogue=val("dialogue").split("\n").filter(Boolean).map(line=>{const i=line.indexOf("|");return i<1?null:{character_id:line.slice(0,i).trim(),text:line.slice(i+1).trim()}});if(dialogue.some(x=>!x))return alert("Formato de diálogo: id|texto, una línea por diálogo.");const known=new Set(project.characters.map(c=>c.id));if(chars.some(c=>!known.has(c))||dialogue.some(d=>!chars.includes(d.character_id)))return alert("Revisa los IDs: cada hablante debe ser un personaje presente en la escena.");const n=Number(val("sceneNo"));if(ep.scenes.some(s=>s.number===n))return alert("Número de escena repetido.");ep.scenes.push({number:n,location:val("location"),time:"",characters:chars,action:val("action"),dialogue,shot:val("shot"),visual_prompt:val("visual"),audio_notes:val("audio"),estimated_seconds:Number(val("duration"))||10});ep.scenes.sort((a,b)=>a.number-b.number);renderScenes();$("sceneNo").value=String(n+1)}
function quality(){const ep=selected();if(!ep)return alert("Selecciona un episodio.");const errors=[],warnings=[];if(!ep.scenes.length)errors.push("El episodio no tiene escenas.");if(!ep.synopsis)warnings.push("Falta sinopsis.");ep.scenes.forEach(s=>{if(!s.action)errors.push("Escena "+s.number+": falta acción.");if(!s.visual_prompt)warnings.push("Escena "+s.number+": falta prompt visual.");s.dialogue.forEach(d=>{if(!s.characters.includes(d.character_id))errors.push("Escena "+s.number+": hablante ausente.")})});if(!ep.cliffhanger)warnings.push("Define un cierre o gancho final.");$("report").innerHTML=(errors.length?'<b class="bad">Bloqueos</b>\n'+errors.map(esc).join("\n"):'<b class="good">Sin bloqueos estructurales</b>')+(warnings.length?'\n\nAvisos\n'+warnings.map(esc).join("\n"):'\n\nSin avisos.');return errors.length===0}
function makePack(){syncForm();const ep=selected();if(!ep)return alert("Selecciona un episodio.");if(!quality())return alert("Corrige los bloqueos antes de exportar.");const guide=guides[project.visual_style];const screenplay={schema_version:1,series:project.title,series_slug:project.title.toLowerCase().replace(/[^a-z0-9]+/g,"-"),episode_number:ep.number,episode_title:ep.title,synopsis:ep.synopsis,genre:project.genre,visual_style:project.visual_style,language:project.language,characters:project.characters.filter(c=>ep.scenes.some(s=>s.characters.includes(c.id))),scenes:ep.scenes,cliffhanger:ep.cliffhanger,canon_facts:ep.canon_facts,deliverables:{short:{enabled:project.formats.includes("short"),aspect_ratio:"9:16",target_seconds:[30,60]},long:{enabled:project.formats.includes("long"),aspect_ratio:"16:9",target_minutes:[5,15]}}};const assets={characters:project.characters.map(c=>({id:c.id,prompt:guide+" "+c.visual_description+" Model sheet: front, profile, three-quarter, expressions.",suggested_path:"assets/characters/"+c.id+"-reference.png",status:"needed"})),scenes:ep.scenes.map(s=>({id:"scene-"+s.number,prompt:guide+" "+s.visual_prompt+" "+s.action+" Location: "+s.location+". Characters: "+s.characters.join(", "),suggested_path:"assets/scenes/scene-"+String(s.number).padStart(3,"0")+"-"+slug(s.location)+".png",status:"needed"}))};const audio={voices:project.characters.map(c=>({character_id:c.id,name:c.name,direction:c.voice_description,status:"unassigned"})),scene_cues:ep.scenes.map(s=>({scene_number:s.number,notes:s.audio_notes,dialogue:s.dialogue})),music_policy:"Solo música original, licenciada o de dominio público."};const pack={schema_version:1,series:project.title,episode:ep.number,production_status:"planning",human_approval_required:true,publishing_enabled:false,engines:{images:"not_configured",animation:"not_configured",voice:"not_configured"}};download("series.json",project);download("screenplay.json",screenplay);download("style-guide.txt",guide);download("asset-manifest.json",assets);download("audio-plan.json",audio);download("production.json",pack);const md="# "+project.title+" · E"+ep.number+" "+ep.title+"\n\n"+ep.scenes.map(s=>"## Escena "+s.number+" — "+s.location+"\n\n"+s.action+"\n\n**Plano:** "+s.shot+"\n\n**Visual:** "+s.visual_prompt+"\n\n"+s.dialogue.map(d=>"**"+d.character_id+":** "+d.text).join("\n")).join("\n\n");download("storyboard.md",md,"text/markdown");$("downloads").textContent="7 archivos exportados. Guarda todos en la misma carpeta."}
const genreDirections={
action:"objetivo físico concreto · obstáculo creciente · decisión con coste",
adventure:"lugar inexplorado · descubrimiento que cambia la misión · umbral hacia lo desconocido",
animation:"premisa visual potente · transformación emocional o lúdica · recompensa visual memorable",
comedy:"malentendido claro · complicaciones crecientes · giro que paga la preparación",
drama:"relación bajo presión · verdad que cambia un vínculo · decisión emocional",
fantasy:"regla del mundo demostrada · coste mágico o verdad prohibida · equilibrio alterado",
historical:"dilema propio de la época · choque entre necesidad y fuerzas históricas · consecuencia verosímil",
horror:"anomalía inquietante · peligro más cercano · revelación que profundiza el miedo",
mystery:"pregunta y pista visible · evidencia que desafía la teoría · revelación con nueva pregunta",
romance:"encuentro significativo · vulnerabilidad o malentendido · decisión que cambia la relación",
"science-fiction":"idea especulativa con consecuencias humanas · dilema tecnológico o ético · elección que pone a prueba la premisa",
"slice-of-life":"situación cotidiana con significado · pequeña ruptura o descubrimiento · cambio íntimo",
sports:"meta medible · contratiempo que prueba al equipo · jugada o resultado decisivo",
thriller:"amenaza urgente · giro que reduce opciones · decisión arriesgada"
};
const shortBeats=[
["cold_open","Gancho visual",.10,"Abrir con una imagen, pregunta o consecuencia intrigante."],
["context","Contexto mínimo",.12,"Presentar quién quiere qué y qué está en juego, sin exposición larga."],
["inciting","Incidente",.14,"Introducir el suceso que rompe la normalidad."],
["escalation","Complicación",.20,"Elevar el coste y obligar al protagonista a actuar."],
["reversal","Giro",.18,"Cambiar la interpretación de una pista, relación o amenaza."],
["choice","Decisión",.14,"Mostrar una elección activa con una consecuencia."],
["payoff","Clímax breve",.08,"Resolver el conflicto inmediato con una imagen o acción clara."],
["hook","Gancho final",.04,"Cerrar con una pregunta, amenaza o revelación que impulse el siguiente episodio."]
];
const longBeats=[
["opening_image","Imagen inicial",.04,"Establecer tono, mundo y una promesa visual."],
["setup","Planteamiento",.10,"Presentar protagonista, deseo, relaciones y normalidad."],
["inciting","Incidente detonante",.08,"Romper el equilibrio con un hecho irreversible."],
["debate","Duda y preparación",.08,"Mostrar riesgos, objeciones y la decisión de entrar en conflicto."],
["first_turn","Primer punto de giro",.12,"Cruzar un umbral que haga imposible volver al estado inicial."],
["pressure","Presión creciente",.14,"Encadenar obstáculos y decisiones con consecuencias."],
["midpoint","Punto medio",.12,"Revelar una verdad o victoria aparente que cambie el objetivo."],
["fallout","Consecuencias",.10,"Hacer que el giro afecte relaciones, recursos y estrategia."],
["crisis","Crisis",.10,"Forzar una elección difícil; evitar soluciones gratuitas."],
["climax","Clímax",.08,"Resolver la pregunta dramática principal del capítulo."],
["resolution","Resolución",.02,"Mostrar el nuevo equilibrio y sus costes."],
["serial_hook","Gancho serial",.02,"Abrir una nueva pregunta coherente con el arco de temporada."]
];
function makeOutline(){
syncForm();
const ep=selected();if(!ep)return alert("Crea y selecciona un episodio primero.");
const format=val("outlineFormat"),seconds=Number(val("outlineSeconds"));
if(!project.formats.includes(format))return alert("Este formato no está habilitado en la biblia de la serie.");
const min=format==="short"?30:300,max=format==="short"?60:900;
if(!Number.isInteger(seconds)||seconds<min||seconds>max)return alert("Duración válida: "+min+"–"+max+" segundos.");
const beats=format==="short"?shortBeats:longBeats;
const focus=project.genre.map(g=>genreDirections[g]).filter(Boolean);
if(!focus.length)return alert("Selecciona al menos un género reconocido.");
let elapsed=0;
const planned=beats.map((beat,index)=>{let duration=index===beats.length-1?seconds-elapsed:Math.round(seconds*beat[2]);elapsed+=duration;return {scene_number:index+1,beat:beat[0],label:beat[1],target_seconds:duration,dramatic_instruction:beat[3],genre_focus:focus,writer_prompt:"Desarrolla este momento para «"+ep.title+"» dentro de «"+project.title+"». Premisa: "+(project.premise||"Por definir")+". Objetivo: "+beat[3]+" Respeta el canon previo y evita resolver conflictos sin coste.",status:"outline_only"}});
const prior=project.episodes.filter(e=>e.number<ep.number).sort((a,b)=>a.number-b.number);
const blueprint={schema_version:1,engine:"purffle_offline_story_blueprint",finished_script:false,external_ai_used:false,series:project.title,episode_number:ep.number,episode_title:ep.title,format,target_seconds:seconds,target_aspect_ratio:format==="short"?"9:16":"16:9",genre_mix:project.genre,visual_style:project.visual_style,premise:project.premise,cast:project.characters.map(c=>({id:c.id,name:c.name,role:c.role})),continuity_context:{previous_episode_titles:prior.slice(-3).map(e=>e.title),previous_canon_facts:[...new Set(prior.flatMap(e=>e.canon_facts||[]))]},beats:planned,writer_checklist:["Cada escena debe cambiar la situación, la información o una relación.","El protagonista debe tomar decisiones; no limitarse a reaccionar.","El giro debe estar preparado por pistas anteriores.","El cierre debe pagar la promesa del episodio y abrir una pregunta nueva.","Mantener el diseño, la voz y los hechos canónicos de los personajes."]};
download("outline-"+format+"-e"+String(ep.number).padStart(3,"0")+".json",blueprint);
$("outlineReport").textContent=planned.map(b=>b.scene_number+". "+b.label+" · "+b.target_seconds+" s\n"+b.dramatic_instruction).join("\n")+"\n\nEscaleta JSON descargada. No es un guion final ni genera imágenes, voces o vídeo.";
}
$("save").onclick=save;$("export").onclick=()=>{syncForm();download("series.json",project)};$("import").onclick=()=>$("file").click();$("file").onchange=async e=>{try{project=JSON.parse(await e.target.files[0].text());fillForm();save()}catch(err){alert("JSON no válido: "+err.message)}};$("addchar").onclick=addCharacter;$("addEpisode").onclick=addEpisode;$("addScene").onclick=addScene;$("quality").onclick=quality;$("pack").onclick=makePack;$("makeOutline").onclick=makeOutline;$("episodeSelect").onchange=()=>{current=Number($("episodeSelect").value);renderScenes()};$("style").onchange=()=>{syncForm();$("styleGuide").textContent=guides[project.visual_style]};
try{const saved=localStorage.getItem("purffle-series-studio-v1");if(saved){project=JSON.parse(saved);fillForm()}}catch(e){console.warn("No se pudo recuperar el proyecto local",e)}render();
