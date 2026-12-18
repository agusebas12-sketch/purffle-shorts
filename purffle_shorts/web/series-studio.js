const $=id=>document.getElementById(id);
let project={title:"",genre:["drama","fantasy","mystery"],visual_style:"realistic",formats:["short"],language:"es",audience:"general",premise:"",world_bible:{setting:"",era:"",rules:[],locations:[],factions:[],timeline:[],glossary:{},canon_constraints:[]},characters:[],episodes:[],seasons:[],version:2};
let current=1;
const guides={
"live-action":"Drama humano de acción real · apariencia y vestuario naturales · luz práctica motivada · cobertura cinematográfica.",
illustrated:"Narrativa ilustrada original · anatomía coherente · rostros expresivos · pincelada y composición cinematográfica.",
realistic:"Drama humano realista · anatomía y materiales naturales · luz físicamente plausible · interpretación contenida.",
photorealistic:"Imagen fotorrealista · piel, ojos, cabello y vestuario naturales · luz práctica cinematográfica · evitar rostros artificiales.",
"semi-realistic":"Personajes humanos semirrealistas · anatomía creíble · rasgos estilizados con moderación · actuación facial legible.",
"stylized-3d":"Personajes humanos 3D estilizados de alta calidad · materiales detallados · rigs faciales expresivos · movimiento natural.",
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
function slug(s){return String(s||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,"").slice(0,48)}
function esc(s){return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function syncForm(){project.title=val("title");project.premise=val("premise");project.genre=val("genres").split(",").map(x=>x.trim()).filter(Boolean);project.visual_style=val("style");project.formats=["short"];project.language=val("language")||"es";project.world_bible.setting=val("world");project.world_bible.canon_constraints=val("canon").split("\n").map(x=>x.trim()).filter(Boolean)}
function fillForm(){ $("title").value=project.title;$("premise").value=project.premise;$("genres").value=project.genre.join(",");$("style").value=project.visual_style;$("formats").value="short · vertical 9:16";$("language").value=project.language;$("world").value=project.world_bible.setting;$("canon").value=(project.world_bible.canon_constraints||[]).join("\n");render()}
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
function addEpisode(){syncForm();const n=Number(val("episodeNo"));if(!n||project.episodes.some(e=>e.number===n))return alert("Número inválido o repetido.");if(!project.seasons.some(s=>s.number===Number(val("season"))))project.seasons.push({number:Number(val("season")),title:val("seasonTitle")||"Temporada "+val("season"),objective:val("seasonGoal"),synopsis:"",episode_numbers:[],planned_reveals:[],finale:""});const season=project.seasons.find(s=>s.number===Number(val("season")));season.episode_numbers.push(n);project.episodes.push({number:n,title:val("episodeTitle"),synopsis:val("synopsis"),status:"planned",short_video:null,scenes:[],cliffhanger:val("cliffhanger"),canon_facts:[]});current=n;render()}
function addScene(){
const ep=selected();if(!ep)return alert("Crea primero un episodio.");
const chars=val("sceneChars").split(",").map(x=>x.trim()).filter(Boolean);
const dialogue=val("dialogue").split("\n").filter(Boolean).map(line=>{const i=line.indexOf("|");return i<1?null:{character_id:line.slice(0,i).trim(),text:line.slice(i+1).trim()}});
if(dialogue.some(x=>!x))return alert("Formato de diálogo: id|texto, una línea por diálogo.");
let performance={};
if(val("performance")){try{performance=JSON.parse(val("performance"));}catch(e){return alert("Las indicaciones de actuación deben ser JSON válido.");}if(!performance||typeof performance!=="object"||Array.isArray(performance))return alert("La actuación debe ser un objeto JSON por ID de personaje.");}
const known=new Set(project.characters.map(c=>c.id));
if(chars.some(c=>!known.has(c))||dialogue.some(d=>!chars.includes(d.character_id))||Object.keys(performance).some(id=>!chars.includes(id)))return alert("Revisa los IDs: cada hablante y cada actuación deben pertenecer a un personaje presente en la escena.");
const n=Number(val("sceneNo"));if(ep.scenes.some(s=>s.number===n))return alert("Número de escena repetido.");
ep.scenes.push({number:n,location:val("location"),time:"",characters:chars,action:val("action"),dialogue,performance,shot:val("shot"),visual_prompt:val("visual"),audio_notes:val("audio"),estimated_seconds:Number(val("duration"))||10});
ep.scenes.sort((a,b)=>a.number-b.number);renderScenes();$("sceneNo").value=String(n+1)
}
function quality(){
const ep=selected();if(!ep)return alert("Selecciona un episodio.");
const errors=[],warnings=[];
const season=project.seasons.find(s=>Array.isArray(s.episode_numbers)&&s.episode_numbers.includes(ep.number));
const duration=ep.scenes.reduce((total,scene)=>total+(Number(scene.estimated_seconds)||0),0);
const knownCharacters=new Set(project.characters.map(character=>character.id));
const sceneNumbers=new Set();
if(!season||season.episode_numbers.length<5)errors.push("Cada temporada debe tener al menos 5 capítulos cortos.");
if(!ep.scenes.length)errors.push("El episodio no tiene escenas.");
if(duration<30||duration>60)errors.push("Duración estimada: "+duration+" s. Cada episodio debe durar entre 30 y 60 segundos.");
if(!ep.synopsis)warnings.push("Falta sinopsis.");
ep.scenes.forEach(s=>{
if(sceneNumbers.has(s.number))errors.push("Número de escena duplicado: "+s.number+".");sceneNumbers.add(s.number);
const present=Array.isArray(s.characters)?s.characters:[];
const dialogue=Array.isArray(s.dialogue)?s.dialogue:[];
if(!s.action)errors.push("Escena "+s.number+": falta acción.");
if(!s.visual_prompt)warnings.push("Escena "+s.number+": falta prompt visual.");
present.forEach(id=>{if(!knownCharacters.has(id))errors.push("Escena "+s.number+": personaje desconocido "+id+".")});
dialogue.forEach(d=>{if(!knownCharacters.has(d.character_id))errors.push("Escena "+s.number+": hablante desconocido "+d.character_id+".");if(!present.includes(d.character_id))errors.push("Escena "+s.number+": hablante ausente.")});
});
if(!ep.cliffhanger)warnings.push("Define un cierre o gancho final.");
$("report").innerHTML=(errors.length?'<b class="bad">Bloqueos</b>\n'+errors.map(esc).join("\n"):'<b class="good">Sin bloqueos estructurales</b>')+(warnings.length?'\n\nAvisos\n'+warnings.map(esc).join("\n"):'\n\nSin avisos.');
return errors.length===0
}
function makePack(){
syncForm();const ep=selected();if(!ep)return alert("Selecciona un episodio.");if(!quality())return alert("Corrige los bloqueos antes de exportar.");
const guide=guides[project.visual_style]||guides.mixed;
const seriesSlug=slug(project.title);
const scenes=ep.scenes.slice().sort((a,b)=>a.number-b.number);
const screenplay={schema_version:1,series:project.title,series_slug:seriesSlug,episode_number:ep.number,episode_title:ep.title,synopsis:ep.synopsis,genre:project.genre,visual_style:project.visual_style,language:project.language,characters:project.characters.filter(c=>scenes.some(s=>s.characters.includes(c.id))),scenes,cliffhanger:ep.cliffhanger,canon_facts:ep.canon_facts||[],deliverable:{format:"short",aspect_ratio:"9:16",target_seconds:[30,60]}};
const styleGuide={medium:guide,rendering:"Dirección visual coherente, proporciones estables y acabado consistente entre planos.",camera:"Composiciones verticales legibles, planos motivados y siluetas claras.",avoid:"No copiar franquicias, personajes existentes, logotipos ni diseños protegidos.",series:project.title,genre_mix:project.genre,language:project.language,audience:project.audience||"general",world_setting:project.world_bible.setting||"",canon_constraints:project.world_bible.canon_constraints||[],character_consistency:"Preservar rostro, cabello, proporciones, vestuario y edad de cada personaje en todos los planos."};
const characterAssets=project.characters.flatMap(c=>[
{asset_id:"character-"+c.id+"-reference",kind:"character_reference",character_id:c.id,status:"needed",prompt:guide+" "+c.visual_description+" Model sheet: front, profile, three-quarter and expressions. Preserve one consistent original design.",suggested_path:"assets/characters/"+c.id+"-reference.png",provenance:"prompt_only_no_image_generated"},
{asset_id:"character-"+c.id+"-sprite",kind:"transparent_character_sprite",character_id:c.id,status:"needed",prompt:guide+" "+c.visual_description+" Full-body isolated character cut-out, neutral standing pose, transparent background, clean silhouette, no text; match the approved model sheet exactly.",suggested_path:"assets/characters/"+c.id+"-sprite.png",provenance:"prompt_only_no_image_generated"}
]);
const sceneAssets=scenes.map(scene=>({asset_id:"scene-"+String(scene.number).padStart(3,"0")+"-keyframe",kind:"scene_keyframe",scene_number:scene.number,status:"needed",prompt:guide+" "+scene.visual_prompt+" "+scene.action+" Characters: "+scene.characters.join(", ")+". Location: "+scene.location+". Maintain original character model consistency.",suggested_path:"assets/scenes/scene-"+String(scene.number).padStart(3,"0")+"-"+slug(scene.location)+".png",provenance:"prompt_only_no_image_generated"}));
const assets={schema_version:1,characters:characterAssets,scenes:sceneAssets};
const motion={schema_version:1,width:720,height:1280,fps:24,scenes:scenes.map(scene=>({scene_number:scene.number,duration:Math.max(1,Number(scene.estimated_seconds)||10),background:"assets/scenes/scene-"+String(scene.number).padStart(3,"0")+"-"+slug(scene.location)+".png",layers:scene.characters.map((characterId,index)=>{const x=Number(((index+1)/(scene.characters.length+1)).toFixed(3));return {character_id:characterId,sprite:"assets/characters/"+characterId+"-sprite.png",keyframes:[{at:0,x,y:0.72,scale:1,rotation:0},{at:1,x:Math.min(0.95,x+0.04),y:0.72,scale:1.03,rotation:0}],status:"needs_sprite_and_motion_review"}})})),notes:["Plantilla editable; no se han generado imágenes.","Los fondos deben ser PNG/JPG y los sprites de personajes PNG transparentes.","Revisa posiciones, escalas y keyframes antes del render.","La animación mueve capas 2D; no incluye rigging, expresiones ni lip-sync."]};
const audio={default_language:project.language,voices:project.characters.map(c=>({character_id:c.id,character_name:c.name,voice_direction:c.voice_description||"Define tono, ritmo y rango emocional.",status:"unassigned"})),scene_cues:scenes.map(scene=>({scene_number:scene.number,notes:scene.audio_notes||"",dialogue:scene.dialogue||[],performance:scene.performance||{}})),music_policy:"Usar solo música original, licenciada o de dominio público."};
const priorEpisodes=project.episodes.filter(item=>item.number<ep.number);
const priorFacts=[...new Set(priorEpisodes.flatMap(item=>item.canon_facts||[]).map(fact=>String(fact).trim()).filter(Boolean))];
const continuityChecks=[];
for(const fact of ep.canon_facts||[])if(priorFacts.includes(String(fact).trim()))continuityChecks.push({level:"warning",code:"repeated-canon-fact",message:"El hecho canónico ya aparece en episodios anteriores: "+fact});
for(const scene of scenes){const unknown=scene.characters.filter(id=>!project.characters.some(character=>character.id===id));if(unknown.length)continuityChecks.push({level:"blocker",code:"unknown-character",message:"Escena "+scene.number+": personajes desconocidos "+unknown.join(", ")});for(const line of scene.dialogue||[])if(!scene.characters.includes(line.character_id))continuityChecks.push({level:"blocker",code:"speaker-not-present",message:"Escena "+scene.number+": habla un personaje que no está presente."})}
if(!continuityChecks.length)continuityChecks.push({level:"ok",code:"continuity-clean",message:"No se detectaron conflictos estructurales."});
if(continuityChecks.some(check=>check.level==="blocker")){alert("Corrige los bloqueos de continuidad antes de exportar.");return}
const continuity={series:seriesSlug,episode_number:ep.number,checks:continuityChecks,prior_episode_count:priorEpisodes.length,prior_canon_facts:priorFacts};
const production={schema_version:1,series:project.title,episode_number:ep.number,deliverables:{short:screenplay.deliverable},production_status:"planning",human_approval_required:true,publishing_enabled:false,quality:{passed:true,checks:[{code:"studio-structural-preflight",level:"ok",message:"Validación estructural del Studio superada; requiere revisión humana."},...continuityChecks]}};
const md="# "+project.title+" · E"+ep.number+" "+ep.title+"\n\n"+scenes.map(scene=>"## Escena "+scene.number+" — "+scene.location+"\n\n**Duración estimada:** "+scene.estimated_seconds+" s\n\n"+scene.action+"\n\n**Plano:** "+(scene.shot||"Por definir")+"\n\n**Visual:** "+scene.visual_prompt+"\n\n"+(scene.dialogue||[]).map(line=>"**"+line.character_id+":** "+line.text).join("\n")).join("\n\n")+"\n\n## Cierre\n\n"+(ep.cliffhanger||"Pendiente")+"\n";
download("screenplay.json",screenplay);download("style-guide.json",styleGuide);download("continuity-report.json",continuity);download("asset-manifest.json",assets);download("motion-manifest.json",motion);download("audio-plan.json",audio);download("production.json",production);download("storyboard.md",md,"text/markdown");
$("downloads").textContent="8 archivos de producción exportados. Guárdalos juntos en production/ del episodio. Los assets siguen pendientes; no se han generado imágenes ni se ha publicado nada.";
}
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
function makeOutline(){
syncForm();
const ep=selected();if(!ep)return alert("Crea y selecciona un episodio primero.");
const format="short",seconds=Number(val("outlineSeconds"));
if(!Number.isInteger(seconds)||seconds<30||seconds>60)return alert("Duración válida: 30–60 segundos.");
const beats=shortBeats;
const focus=project.genre.map(g=>genreDirections[g]).filter(Boolean);
if(!focus.length)return alert("Selecciona al menos un género reconocido.");
let elapsed=0;
const planned=beats.map((beat,index)=>{let duration=index===beats.length-1?seconds-elapsed:Math.round(seconds*beat[2]);elapsed+=duration;return {scene_number:index+1,beat:beat[0],label:beat[1],target_seconds:duration,dramatic_instruction:beat[3],genre_focus:focus,writer_prompt:"Desarrolla este momento para «"+ep.title+"» dentro de «"+project.title+"». Premisa: "+(project.premise||"Por definir")+". Objetivo: "+beat[3]+" Respeta el canon previo y evita resolver conflictos sin coste.",status:"outline_only"}});
const prior=project.episodes.filter(e=>e.number<ep.number).sort((a,b)=>a.number-b.number);
const blueprint={schema_version:1,engine:"purffle_offline_story_blueprint",finished_script:false,external_ai_used:false,series:project.title,episode_number:ep.number,episode_title:ep.title,format,target_seconds:seconds,target_aspect_ratio:"9:16",genre_mix:project.genre,visual_style:project.visual_style,premise:project.premise,cast:project.characters.map(c=>({id:c.id,name:c.name,role:c.role})),continuity_context:{previous_episode_titles:prior.slice(-3).map(e=>e.title),previous_canon_facts:[...new Set(prior.flatMap(e=>e.canon_facts||[]))]},beats:planned,writer_checklist:["Cada escena debe cambiar la situación, la información o una relación.","El protagonista debe tomar decisiones; no limitarse a reaccionar.","El giro debe estar preparado por pistas anteriores.","El cierre debe pagar la promesa del episodio y abrir una pregunta nueva.","Mantener el diseño, la voz y los hechos canónicos de los personajes."]};
download("outline-"+format+"-e"+String(ep.number).padStart(3,"0")+".json",blueprint);
$("outlineReport").textContent=planned.map(b=>b.scene_number+". "+b.label+" · "+b.target_seconds+" s\n"+b.dramatic_instruction).join("\n")+"\n\nEscaleta JSON descargada. No es un guion final ni genera imágenes, voces o vídeo.";
}
$("save").onclick=save;$("export").onclick=()=>{syncForm();download("series.json",project)};$("import").onclick=()=>$("file").click();$("file").onchange=async e=>{try{project=JSON.parse(await e.target.files[0].text());fillForm();save()}catch(err){alert("JSON no válido: "+err.message)}};$("addchar").onclick=addCharacter;$("addEpisode").onclick=addEpisode;$("addScene").onclick=addScene;$("quality").onclick=quality;$("pack").onclick=makePack;$("makeOutline").onclick=makeOutline;$("episodeSelect").onchange=()=>{current=Number($("episodeSelect").value);renderScenes()};$("style").onchange=()=>{syncForm();$("styleGuide").textContent=guides[project.visual_style]};
try{const saved=localStorage.getItem("purffle-series-studio-v1");if(saved){project=JSON.parse(saved);fillForm()}}catch(e){console.warn("No se pudo recuperar el proyecto local",e)}render();
