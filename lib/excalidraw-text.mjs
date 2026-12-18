// Excalidraw's readable Markdown sections are authoritative; never decode scene data.
export function isDrawing(text) {
  const front=String(text).match(/^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/);
  return !!front&&/^excalidraw-plugin:\s*(?:parsed|raw)\s*$/m.test(front[1]);
}
export function drawingText(text) {
  if(!isDrawing(text))return text;
  const scene=text.search(/^## Drawing\s*$/m);let result=scene<0?text:text.slice(0,scene);
  result=result.replace(/^==⚠[^\n]*\n?/gm,'').replace(/^%%\s*$/gm,'');
  return result.replace(/^([A-Za-z0-9_-]{8,64}):[ \t]*(?=\[\[|https?:|\$\$)/gm,'').trim();
}
export function previewPath(path) {return path.replace(/\.md$/i,'.svg');}
