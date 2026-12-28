import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
from types import SimpleNamespace as Obj
from solidworks_direct.core import SWError
from solidworks_direct.runtime import Manager,Meter
from solidworks_direct.planning import planning,select,RULES
from solidworks_direct.drawing import analyze,measurements
from run import plan
from live_cases import device,rotated,pattern
from assembly import validate
from qualify import stack
from PIL import Image
import importlib.util

class Runtime(unittest.TestCase):
    def test_keywords(self):
        for mode,words in RULES.items():
            for word in words.split():
                self.assertEqual(select(word),mode)
        self.assertEqual(select("大概外形，不要拿去加工"),"schematic")
        self.assertEqual(select("出零件图","engineering"),"engineering")
        self.assertEqual(select(""),"engineering")

    def test_policies(self):
        result=planning(dict(intent="就在我现在这个SW窗口里画论文插图，所有草图全部全定义",visualization="batch",precision=.0001))
        self.assertEqual((result["modeling_mode"],result["visualization"],result["mode"],result["precision"]),("schematic","visible","strict",.0001))
        for job in (dict(mode="schematic"),dict(window_limit=0),dict(modeling_mode="strict"),dict(resource_limits=dict(gdi=-1))):
            self.assertRaises(SWError,planning,job)

    def test_compile(self):
        from solidworks_direct.planning import compile_structure
        j=json.loads((Path(__file__).parent.parent/"examples"/"group.json").read_text(encoding="utf8"))
        part=compile_structure(j)
        self.assertEqual(part["solids"],2)
        self.assertEqual(part["ops"][3][0],"separate")
        self.assertRaises(SWError,compile_structure,dict(j,modeling_mode="manufacturing"))
        self.assertRaises(SWError,compile_structure,dict(j,parts={}))
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(len(plan(dict(part,directory=folder))[1]),4)

    def test_mixed(self):
        comps={"a":dict(display_group="壳",weld_group="筒"),"b":dict(display_group="壳",modeling_mode="manufacturing"),
               "c":dict(display_group="壳",moving=True),"d":dict(display_group="壳",split_as="单件")}
        j=dict(structure=dict(components=comps),modeling_mode="schematic")
        self.assertEqual(set(planning(j)["groups"]),{"壳","b","c","单件"})
        self.assertFalse(planning(j)["production_confirmed"])

    def test_protect(self):
        with tempfile.TemporaryDirectory() as folder:
            file=Path(folder)/"原有.SLDPRT"
            file.touch()
            doc=Obj(GetPathName=str(file),GetTitle=file.name,Visible=True,GetSaveFlag=True)
            app=Obj(GetDocuments=[doc],GetOpenDocumentByName=lambda _:doc,CloseDoc=Mock())
            m=Manager(Obj(pid=0,app=app))
            m.root=file.parent
            m.paths={file}
            m.initial={str(file).casefold()}
            m.sample=Mock()
            m.release(file)
            m.initial.clear()
            self.assertRaises(SWError,m.release,file)
            self.assertRaises(SWError,m.release,file.parent/"other.SLDPRT")
            app.CloseDoc.assert_not_called()

    def test_rebuild_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"A.SLDPRT"
            path.write_text("first")
            d=Obj(GetType=1,GetPathName=str(path),GetSaveFlag=True,Visible=False,Save3=Mock())
            m=Manager(Obj(pid=0,app=Obj(GetDocuments=[d])))
            m.log=Path(folder)/"log.jsonl"
            m.paths={path}
            self.assertRaises(SWError,m.save_generated_refs,{"A":path})
            m.record(path)
            d.Visible=True
            self.assertRaises(SWError,m.save_generated_refs,{"A":path})
            d.Visible=False
            path.write_text("edited")
            self.assertRaises(SWError,m.save_generated_refs,{"A":path})
            d.Save3.assert_not_called()

    def test_strict_budget(self):
        session=Obj(pid=0,documents=lambda:[])
        m=Manager(session)
        with tempfile.TemporaryDirectory() as folder:
            self.assertRaises(SWError,m.configure,dict(parts={"A":{}},window_limit=1,visualization="visible"),folder)

    def test_unmanaged_windows(self):
        docs=[Obj(ModelDoc=Obj(GetTitle=str(i),GetPathName="",Visible=True)) for i in range(8)]
        app=Obj(Frame=Obj(ModelWindows=docs),GetDocumentCount=len(docs),ActiveDoc=None)
        mgr=Manager(Obj(pid=os.getpid(),app=app))
        row=mgr.sample("inspect")
        self.assertEqual(row["windows"],8)
        self.assertEqual(row["project_windows"],0)

    def test_meter(self):
        m=Meter(os.getpid())
        self.assertIsNone(m.read()["cpu_pct"])
        self.assertGreater(m.read()["handles"],0)

    def test_examples(self):
        with tempfile.TemporaryDirectory() as folder:
            for j in [*(device(k) for k in RULES),rotated(),pattern("linear"),pattern("circular")]:
                validate(dict(j,directory=folder),plan)
        j=stack("test",100,205)
        self.assertEqual((len(j["parts"]),len(j["items"]),len(j["mates"])),(100,205,408))

    def test_views(self):
        a=dict(calibration=dict(value=1,unit="in",points=[[0,0],[10,0]]),dimensions=[dict(name="孔",points=[[0,0],[5,0]])])
        b=dict(calibration=dict(value=1,unit="cm",points=[[0,0],[100,0]]),dimensions=[dict(name="孔",value=12)])
        r=measurements(dict(a=a,b=b),.01)
        self.assertEqual(r["scales_mm_px"],dict(a=2.54,b=.1))
        self.assertTrue(r["dimensions"]["孔"]["review"])
        self.assertEqual(r["dimensions"]["孔"]["selected_mm"],12)
        self.assertRaises(SWError,measurements,dict(a=dict(dimensions=a["dimensions"])),.01)
        a["dimensions"][0]["value"]=14
        self.assertTrue(measurements(dict(a=a,b=b),.01)["dimensions"]["孔"]["conflicting_labels"])

    def test_image(self):
        with tempfile.TemporaryDirectory() as folder:
            src=Path(folder)/"图.png"
            Image.new("RGB",(50,50)).save(src)
            j=dict(source=str(src),output=str(src.parent/"新"),renders=dict(crop=dict(clip_px=[0,0,20,10])),
                   compare=dict(pair=dict(reference=str(src),projection=str(src))))
            result=json.loads(Path(analyze(j)["file"]).read_text(encoding="utf8"))
            self.assertEqual(result["difference"]["pair"]["mean_gray"],0)
            self.assertRaises(FileExistsError,analyze,j)

    @unittest.skipUnless(importlib.util.find_spec("pymupdf"),"optional PyMuPDF")
    def test_pdf(self):
        import pymupdf as pdf
        with tempfile.TemporaryDirectory() as folder:
            src=Path(folder)/"sample.pdf"
            with pdf.open() as book:
                page=book.new_page(width=200,height=120)
                page.draw_line((12,80),(156,80))
                page.insert_text((15,45),"100 mm")
                book.save(src)
            j=dict(source=str(src),output=str(src.parent/"renders"),renders=dict(detail=dict(clip_pt=[0,0,180,90],dpi=360)))
            r=json.loads(Path(analyze(j)["file"]).read_text(encoding="utf8"))["renders"]["detail"]
            self.assertEqual(r["size"],[900,450])
            self.assertEqual(len(r["lines"]),1)
            self.assertEqual(r["candidates"][0][4],"100")

