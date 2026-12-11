// Approval page - math in the text.
//
// A model may write math in a goal or a task: $x^2$, \(x^2\), $$...$$ or \[...\]. With
// the bundled katex.js (vendor/, served only when its hash is the pinned one) math()
// draws each formula as MathML, which the browser lays out itself: no stylesheet, no
// fonts. The text around it is escaped as html`` escapes any ${value}. Without katex.js,
// or for a formula that does not parse, the text shows exactly as the model wrote it.
//
// A single $ is common outside math ($HOME, US$5, "$5 and $10", "$10 정도 ($HOME"), so
// $...$ counts only on one line, with no space just inside either $ and no ASCII letter
// or digit just outside either.
//
// A model writes JSON, where \f \b \t \r \n are escapes: "\frac" arrives as a form feed
// followed by "rac". Inside a formula, and only there, those characters are put back as
// the backslash and letter they were. A line break is put back only before what follows
// \n in a command (\neq, \nabla, \nu...), since display math may break lines.
//
// The human approves what they read, so a drawn formula carries its source as a
// tooltip: \phantom or \color cannot hide from them what the model wrote.
const MATH_N='(?:eq|e|abla|u|ot|otin|eg|i|mid|leq|geq|less|gtr|exists|parallel|sim|'+
  'cong|subseteq|supseteq|subset|supset|leftarrow|rightarrow|Leftarrow|Rightarrow|'+
  'leftrightarrow|ewline|prec|succ|vdash)(?![A-Za-z])';
const MATH_RE=new RegExp([
  String.raw`\$\$([\s\S]+?)\$\$`,
  String.raw`\\\[([\s\S]+?)\\\]`,
  String.raw`\\\(([\s\S]+?)\\\)`,
  String.raw`(?<![\\$A-Za-z0-9])\$(?![ \xa0$]|\n(?!${MATH_N}))`+
    String.raw`((?:[^$\n\\]|\\[^\n]|\n(?=${MATH_N}))+?)(?<![ \xa0\n])\$(?![A-Za-z0-9])`,
].join('|'),'g');
const MATH_LF=new RegExp(String.raw`\n(?=${MATH_N})`,'g');
const KATEX_OPTIONS={output:'mathml',throwOnError:true,trust:false,strict:'ignore',
  maxSize:20,maxExpand:500};

// The formula as the model meant it, before JSON turned its backslashes into controls.
function texRepair(tex){
  return tex.replace(/\f/g,'\\f').replace(/[\b]/g,'\\b')
    .replace(/\t(?=[A-Za-z])/g,'\\t').replace(/\r(?=[A-Za-z])/g,'\\r')
    .replace(MATH_LF,'\\n');
}
function formula(raw,tex,display){
  const source=texRepair(tex);
  try{
    const drawn=katex.renderToString(source,Object.assign({displayMode:display},KATEX_OPTIONS));
    return `<span class="math${display?' block':''}" title="${esc(source.trim())}">${drawn}</span>`;
  }catch(e){
    return esc(raw);
  }
}
// Text from the server, with its math drawn: use ${math(t.title)} where ${t.title}
// would be. Text with no math is exactly what ${t.title} puts in.
function math(text){
  const s=text==null||text===false?'':String(text);
  if(typeof katex==='undefined'||!/[$\\]/.test(s))return new Html(esc(s));
  let out='',last=0;
  for(const m of s.matchAll(MATH_RE)){
    const tex=m[1]??m[2]??m[3]??m[4];
    out+=esc(s.slice(last,m.index))+formula(m[0],tex,m[1]!=null||m[2]!=null);
    last=m.index+m[0].length;
  }
  return new Html(out+esc(s.slice(last)));
}
