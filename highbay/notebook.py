"""Compile the Markdown notebook into one searchable, offline HTML file."""
import argparse
import base64
from html import escape
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT = Path.home()/"xpro/knowledge/index.html"


def compile_book(out, photos=None):
    cards = []
    categories = []
    for chunk in (HERE/"knowledge.md").read_text().split("\n## ")[1:]:
        head, body = chunk.strip().split("\n", 1)
        cat, title = map(str.strip, head.split("|", 1))
        if cat not in categories:
            categories.append(cat)
        paragraphs = "".join("<p>"+escape(x.strip())+"</p>" for x in body.split("\n\n"))
        cards.append(f'<details data-cat="{escape(cat)}"><summary><small>{escape(cat)}</small>{escape(title)}</summary>{paragraphs}</details>')
    nav = "".join(f'<button data-filter="{escape(cat)}">{escape(cat)}</button>' for cat in ["全部"]+categories)
    gallery = ""
    if photos:
        images, buttons = [], []
        for i,(file, label) in enumerate([("base","基础光照"),("aqua","冷色补光"),("low","补光 · 轻雾"),("high","补光 · 浓雾")]):
            raw=(photos/(file+".png")).read_bytes()
            if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError(file)
            data=base64.b64encode(raw).decode("ascii")
            hidden=" hidden" if i else ""
            images.append(f'<img{hidden} src="data:image/png;base64,{data}" alt="{label}">')
            buttons.append(f'<button data-photo="{i}">{label}</button>')
        gallery='<figure>' + "".join(images) + '<figcaption>'+ "".join(buttons)+'</figcaption><p>同一水下机位的 PXR 视口截图。后三张固定 Aqua 光照，比较远处蓝色物体和池壁长孔。雾效仅供预览。</p></figure>'
    template=json.dumps((HERE/"template.md").read_text(),ensure_ascii=False).replace("<","\\u003c")
    html=r"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Highbay · 水下机器人科研笔记</title><style>
*{box-sizing:border-box}body{background:#eef4f3;color:#122f3e;font:16px/1.8 system-ui,sans-serif;margin:0}
main,header>div{width:min(1100px,93%);margin:auto}header{background:#092f3e;color:#f3ffff;padding:32px 0 50px}header b{color:#91e8d2;font-size:13px;letter-spacing:.12em}h1{margin:0;font-size:clamp(25px,4.2vw,40px)}main{margin-top:-28px;padding-bottom:40px}
section,aside,figure{padding:21px;border-radius:16px;background:#fff;margin:0 0 16px;border:1px solid #d8e4e4}
figure{display:grid;grid-template-columns:1.55fr 1fr;gap:8px 24px;align-items:center}img{width:100%;border-radius:10px;grid-row:1/3}figcaption{align-self:end}figure p{align-self:start;color:#47606e;font-size:15px}
figcaption:before{content:"环境对照  /  Highbay+";display:block;margin:0 0 12px;font-weight:bold;font-size:18px}nav,figcaption,footer{display:flex;gap:6px;flex-wrap:wrap}figcaption:before{width:100%}button,textarea,input{font:inherit;color:inherit;border:1px solid #c8d9dc;border-radius:9px}
input,textarea{width:100%;padding:10px 13px}textarea{resize:vertical;font-size:14px;line-height:1.7;min-height:320px}
button{font-size:14px;background:#f3f8f8;padding:6px 12px;color:#096260;cursor:pointer}button.active,button:hover{color:white;background:#006b63}
nav{margin:12px 0}small{color:#006b63;background:#e7f6f1;padding:3px 7px;border-radius:4px;margin-right:8px;font-weight:normal}
details{border-top:1px solid #dfe9eb}summary{padding:15px 0;cursor:pointer;font-weight:bold}p{margin:4px 0 15px;overflow-wrap:anywhere}details p:last-child{color:#3d6170;font-size:15px}
.grid{display:grid;grid-template-columns:1.8fr 1fr;gap:16px;align-items:start}aside{position:sticky;top:14px}h2{font-size:20px;margin:0 0 10px}aside p,#count{color:#496675;font-size:14px}footer{margin-top:10px}
a{color:#06685e}button:focus-visible,summary:focus-visible{outline:3px solid #1ca88c} [hidden]{display:none!important}
@media(max-width:800px){figure,.grid{grid-template-columns:1fr}img{grid-row:auto}figure,aside,section{padding:15px}figcaption:before{margin:0}aside{position:static}}
</style>
<header><div><b>X-PROGRAM　 /　 HIGHBAY 1.1</b><h1>水下机器人科研笔记</h1>从池中观察到可复现的实验</div></header>
<main>@GALLERY@<div class="grid"><section>
<input type="search" aria-label="查找主题" id="q" placeholder="搜索浮力、MPC、下沉、换池…">
<nav>@NAV@</nav><p id="count" aria-live="polite"></p>@CARDS@
</section><aside><h2>我的实验记录</h2>
<p>选择“使用模板”开始记录。草稿保存在当前浏览器，重要记录请导出到仓库外。</p>
<textarea id="note" aria-label="实验草稿" placeholder="研究问题、观察、证据、下一步…"></textarea>
<footer><button id="preset">使用模板</button><button id="save" class="active">导出 Markdown</button></footer>
<p id="msg" aria-live="polite"></p>
<p>水波公式参考 <a target="_blank" rel="noopener" href="https://web.mit.edu/13.012/www/handouts/Free-Surface%20Waves_note.pdf#page=10">MIT 自由表面波讲义</a>。项目代码位置均相对于交付扩展目录或本仓库的 highbay 目录。</p>@LINKS@
</aside></div></main>
<script>
const byId=id=>document.getElementById(id),all=s=>[...document.querySelectorAll(s)];
const q=byId("q"),note=byId("note"),msg=byId("msg"),groups=all("[data-filter]"),cards=all("details");
let selected="全部";
function search(){
 const terms=q.value.trim().toLowerCase().split(/\s+/);
 let found=0;
 for(const item of cards){
 item.hidden=!(selected==="全部"||selected===item.dataset.cat)||!terms.every(t=>item.textContent.toLowerCase().includes(t));
 if(!item.hidden) found++;
 item.open=(!item.hidden&&q.value.trim()!=="")
 }
 groups.forEach(b=>b.classList.toggle("active",b.dataset.filter===selected));
 byId("count").textContent=found?found+" 篇 · 点击标题展开":"没有找到匹配内容，请切回全部或更换关键词。"
}
groups.forEach(b=>b.onclick=()=>{selected=b.dataset.filter;search()});q.oninput=search;search();
function photo(i){
 all("figure img").forEach((im,n)=>im.hidden=n!==i);
 all("[data-photo]").forEach((b,n)=>b.classList.toggle("active",n===i))
}
all("[data-photo]").forEach((b,i)=>b.onclick=()=>photo(i));photo(0);
const key="xprogram-note-v1-"+location.pathname;
try{note.value=localStorage.getItem(key)||""}catch{}
note.oninput=()=>{try{localStorage.setItem(key,note.value);msg.textContent="草稿已存入本浏览器"}catch{msg.textContent="此浏览器无法保存本地草稿，请导出文件。"}};
byId("preset").onclick=()=>{if(note.value.trim())note.value+="\n\n";note.value+=@TEMPLATE@;note.oninput();note.focus()};
byId("save").onclick=()=>{
 if(!note.value.trim()){msg.textContent="先记录内容或插入模板。";return}
 const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([note.value],{type:"text/markdown;charset=utf-8"}));
 a.download="Highbay-"+new Date().toISOString().slice(0,10)+".md";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
};
</script></html>"""
    links="".join(f'<p><a href="{f}">{label}</a></p>' for f,label in [
        ("Highbay-lesson.html","浮力、阻力与实测曲线互动课"),
        ("Highbay-guide.html","打开与修改泳池"),
        ("Highbay-water.mp4","水纹预览视频")] if (out.parent/f).is_file())
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(html.replace("@GALLERY@",gallery).replace("@CARDS@","".join(cards))
                   .replace("@NAV@",nav).replace("@TEMPLATE@",template).replace("@LINKS@",links))
    print(len(cards),"篇",out)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,default=DEFAULT)
    p.add_argument("--photos",type=Path,help="可选，本机 smoke 截图目录")
    options=p.parse_args()
    compile_book(options.out,options.photos)
