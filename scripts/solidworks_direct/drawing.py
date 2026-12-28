"""Local drawings. The caller supplies view regions and correspondence, never infer a common scale."""
from pathlib import Path
import math,json,re
from PIL import Image,ImageChops,ImageStat,ImageOps
from .core import require,project_path

def mm(v,unit="mm"):
    value=float(v)*{"mm":1,"cm":10,"m":1000,"in":25.4,"inch":25.4,"μm":.001}[unit]
    require(math.isfinite(value),"invalid dimension")
    return value

def measurements(views,tolerance):
    groups={}
    scales={}
    require(math.isfinite(tolerance) and tolerance>=0,"cross-view tolerance")
    for view,v in views.items():
        scale=None
        def distance(points):
            a,b=points
            require(len(a)==len(b)==2 and 0<math.dist(a,b)<math.inf,"invalid calibration/segment")
            return math.dist(a,b)
        if "calibration" in v:
            c=v["calibration"]
            scale=mm(c["value"],c.get("unit","mm"))/distance(c["points"])
            require(scale>0,"invalid scale")
            scales[view]=scale
        for r in v.get("dimensions",[]):
            marked="value" in r
            require(marked or "points" in r,"missing measured points")
            require(marked or scale is not None,"view requires its own calibration: "+view)
            px=distance(r["points"]) if "points" in r else None
            value=mm(r["value"],r.get("unit","mm")) if marked else px*scale
            groups.setdefault(r["name"],[]).append(dict(view=view,mm=value,marked=marked,px=px,source=r))
    result={}
    for k,rows in groups.items():
        marks=[r["mm"] for r in rows if r["marked"]]
        values=[r["mm"] for r in rows]
        conflict=bool(marks) and max(marks)-min(marks)>tolerance
        result[k]=dict(rows=rows,selected_mm=None if conflict else marks[0] if marks else None,
                       estimated=not marks,conflicting_labels=conflict,review=max(values)-min(values)>tolerance or not marks)
    return dict(scales_mm_px=scales,dimensions=result)

def analyze(job):
    src=Path(job["source"]).resolve(strict=True)
    dest=Path(job["output"]).resolve()
    data=measurements(job.get("views",{}),job.get("tolerance_mm",0.01))
    data.update(source=str(src),views=job.get("views",{}),renders={},pages=[])
    dest.mkdir(parents=True)
    if src.suffix.lower()==".pdf":
        try:
            import pymupdf as pdf
        except ImportError:
            import sys
            hint=Path(__file__).parents[1]/"pdf.local"
            require(hint.is_file(),"PyMuPDF not available. See references/drawing.md")
            sys.path.append(str(Path(hint.read_text(encoding="utf-8-sig").strip()).resolve(strict=True)))
            import pymupdf as pdf
        with pdf.open(src) as doc:
            for page in doc:
                data["pages"].append(dict(page=page.number+1,rect_pt=list(page.rect),rotation=page.rotation))
            for name,r in job.get("renders",{"page1":{}}).items():
                project_path("check",name+".png")
                require(1<=r.get("page",1)<=len(doc),"page")
                page=doc[r.get("page",1)-1]
                clip=pdf.Rect(r["clip_pt"]) if "clip_pt" in r else page.rect
                dpi=r.get("dpi",300)
                require(page.rect.contains(clip) and not clip.is_empty and 0<dpi and clip.width*clip.height*(dpi/72)**2<=100000000,"render size/region")
                pix=page.get_pixmap(clip=clip,dpi=dpi)
                filename=dest/(name+".png")
                with filename.open("xb") as stream:
                    stream.write(pix.tobytes("png"))
                words=page.get_text("words")
                lines=[[list(x[1]),list(x[2])] for path in page.get_drawings() for x in path["items"] if x[0]=="l"]
                data["renders"][name]=dict(options=r,origin_px=[pix.x,pix.y],dpi=dpi,size=[pix.width,pix.height],words=words,
                                          candidates=[w for w in words if re.search(r"\d",w[4])],lines=lines)
    else:
        with Image.open(src) as im:
            data["pages"].append(dict(size=im.size))
            for name,r in job.get("renders",{}).items():
                project_path("check",name+".png")
                part=im.crop(r["clip_px"])
                with (dest/(name+".png")).open("xb") as f:
                    part.resize([round(v*r.get("zoom",2)) for v in part.size]).save(f,"PNG")
    for name,r in job.get("compare",{}).items():
        project_path("check",name+".png")
        with Image.open(r["reference"]) as a,Image.open(r["projection"]) as b:
            require(a.size==b.size,"align image pairs before comparison")
            diff=ImageChops.difference(ImageOps.grayscale(a),ImageOps.grayscale(b))
            data.setdefault("difference",{})[name]=dict(mean_gray=ImageStat.Stat(diff).mean[0],inputs=r)
            with (dest/(name+".png")).open("xb") as f:
                diff.save(f,"PNG")
    path=dest/"analysis.json"
    path.write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding="utf8")
    return dict(file=str(path),pages=len(data["pages"]),review=[k for k,r in data["dimensions"].items() if r["review"]])

