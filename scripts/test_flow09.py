"""No running SW needed. There are no real CAD files in these tests."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
from graphlib import CycleError

from solidworks_direct.core import SWError
from solidworks_direct.master import resolve, dependencies, digest, fingerprint, stale
from solidworks_direct.parameters import equation_order
from workflow import preflight, compare_part, write, package, read, verify_refs, verify_files
import project


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "独立项目"
        self.root.mkdir()
        self.path = self.root / "轴.SLDPRT"
        self.path.write_bytes(b"mock")
        self.files = {self.path.name: digest(self.path)}
        self.state = dict(root=str(self.root), files=self.files)
        self.job = dict(master=dict(D=500, t=3), modeling_mode="manufacturing",
                        derived=dict(R="OD/2", OD="D+2*t"), limits=dict(D=[50,600]),
                        template=dict(parts={"轴":dict(ops=[["circle","圆","=R"]],
                                                       equations={"厚度":"{t}mm"})}))

    def test_master(self):
        r = dependencies(self.job)
        self.assertEqual(r["script_parts"]["轴"], ["D", "OD", "R", "t"])
        self.assertEqual(r["native_equations"]["轴"], ["厚度"])
        self.assertEqual(r["order"], ["D", "t", "OD", "R"])
        self.assertEqual(resolve(self.job)[1]["modeling_mode"],"manufacturing")
        self.assertEqual(resolve(self.job)[1]["parts"]["轴"]["ops"][0][2],253)
        self.assertRaises(SWError, resolve, dict(self.job,master=dict(D=700,t=5)))

    def test_dirty(self):
        preflight(self.root,self.state,[self.path],[])
        self.assertRaises(SWError,preflight,self.root,self.state,[self.path],
                          [dict(path=str(self.path),dirty=True)])
        self.path.write_bytes(b"manual")
        self.assertRaises(SWError,preflight,self.root,self.state,[self.path],[])

    def test_unknown(self):
        self.assertRaises(SWError,preflight,self.root,dict(files={}),[self.path],[])
        self.assertRaises(SWError,verify_files,self.root,{"../ax":""})

    def test_rollback_log(self):
        f = self.root / "progress.json"
        write(f, self.state)
        self.assertRaises(ValueError,write,f,dict(area=float("nan")))
        self.assertEqual(json.loads(read(f)),self.state)

    def test_equation(self):
        self.assertEqual(equation_order({"a":'"b"+1',"b":"1mm"}),["b","a"])
        self.assertRaises(CycleError,equation_order,{"a":'"b"'},[dict(key="b",depends=["a"])])
        self.assertRaises(SWError,equation_order,{'A"':"3"})

    def test_shape(self):
        row = dict(solids=2, volume_mm3=21, bounds_mm=[[0,0,0],[3,3,3]],
                   features={"F":[0,False]}, sketches={"圆":3})
        compare_part(row,row)
        for k,v in dict(solids=1,volume_mm3=19, bounds_mm=[[0,0,-3],[3,3,0]],
                        features={},sketches={"圆":2}).items():
            self.assertRaises(SWError,compare_part,row,dict(row,**{k:v}))

    def test_pack(self):
        write(self.root/"manifest.json",dict(sources=self.files, derived={}))
        write(self.root/"task.json",self.job)
        write(self.root/"progress.json",dict(self.state,job=fingerprint(self.job)))
        (self.root/"unrelated.png").write_bytes(b"private")
        r = package(self.root)
        with zipfile.ZipFile(r["path"]) as z:
            self.assertNotIn("unrelated.png",z.namelist())
            self.assertEqual(z.read(self.path.name),b"mock")
            verify_files(self.root,json.loads(z.read("checksums.json")))
        self.assertRaises(FileExistsError, package, self.root)

    def test_reference(self):
        assy = self.root/"总装.SLDASM"
        assy.write_bytes(b"assembly")
        self.files[assy.name] = digest(assy)
        app = SimpleNamespace(GetDocumentDependencies2=lambda p,*args:
                              [] if p==str(self.path) else ["轴",str(self.path)])
        self.assertEqual(verify_refs(self.root,self.files,app)["links"],1)
        job = dict(file=assy.name,items=[["A","轴",0,0,0]])
        self.assertEqual(verify_refs(self.root,self.files,app,job)["links"],1)
        job["items"].append(["B","其他",0,0,0])
        self.assertRaises(SWError,verify_refs,self.root,self.files,app,job)
        app.GetDocumentDependencies2 = lambda *args: []
        self.assertRaises(SWError,verify_refs,self.root,self.files,app)

    def test_disconnect_resume(self):
        job = dict(master={},template=dict(file="test.SLDASM",parts={"轴":{"ops":[]}},
                   directory=str(self.root/"new"),items=[["A","轴",0,0,0]],mates=[]))
        root = self.root/"new"
        with patch.object(project,"connect",side_effect=RuntimeError("offline")):
            self.assertRaisesRegex(RuntimeError, "offline", project.run, job, None, Mock())
            state = json.loads(read(root/"progress.json"))
            self.assertEqual(state["status"],"failed")
            self.assertEqual(state["step"],"connect")
            self.assertEqual(len(state["pending"]),4)
            self.assertRaisesRegex(RuntimeError,"offline",project.run,job,None,Mock(),root)
            self.assertRaises(SWError,project.run,dict(job,master={"X":9}),None,Mock(),root)
            target = root/"轴.SLDPRT"
            target.write_bytes(b"untracked")
            self.assertRaises(SWError,project.run,job,None,Mock(),root)
            self.assertEqual(target.read_bytes(),b"untracked")

    def test_checkpoint_after_save(self):
        root = self.root/"build"
        job = dict(master={},template=dict(file="test.SLDASM",parts={"轴":{"ops":[["circle","圆",4]]}},
                   directory=str(root),items=[["A","轴",0,0,0]],mates=[]))
        session = Mock(pid=11)
        session.manager.saved={}
        session.manager.save_generated_refs.return_value={}
        session.manager.configure.return_value = dict(modeling_mode="engineering")
        session.documents.return_value = []
        session.manager.release.side_effect = [RuntimeError("synthetic interruption"),None]
        def create(s,path,*args):
            path.write_bytes(b"part")
            return dict(proofs={}, features={"Sketch1":[0,False]},sketches={"Sketch1":3},
                        solids=1,measured={"dimensions":{}})
        def make(s,block,files,path):
            path.write_bytes(b"assy")
            a = Mock(events=[],components={"A":SimpleNamespace(Name2="Ax-1")})
            a.doc.ViewZoomtofit2 = lambda: True
            return a, dict(components={"A":{}},mates={},interference=0)
        with (patch.object(project,"connect",return_value=session),
              patch.object(project,"build_one",side_effect=create) as build,
              patch.object(project,"active",return_value=Mock()),
              patch.object(project,"make",side_effect=make) as assemble,
              patch.object(project,"recheck_part") as recheck,
              patch.object(project,"audit",return_value=dict(passed=True,summary={},rows=[])),
              patch.object(project,"properties",return_value={}),
              patch.object(project,"recheck_assembly") as reopened):
            self.assertRaisesRegex(RuntimeError, "synthetic interruption", project.run, job,None,Mock())
            state = json.loads(read(root/"progress.json"))
            self.assertEqual(Path(state["last_saved"]),root/"轴.SLDPRT")
            self.assertNotIn("轴.SLDPRT",state["pending"])
            project.run(job,None,Mock(),root)
            self.assertEqual(build.call_count,1)
            self.assertEqual(assemble.call_count,1)
            self.assertEqual(recheck.call_count,1)
            self.assertEqual(reopened.call_count,1)
            self.assertFalse(stale(root,job)["stale"])
            self.assertEqual(json.loads(read(root/"progress.json"))["pending"],[])
            self.assertRaises(SWError,project.run,job,None,Mock(),root)

    def test_repair(self):
        state = dict(self.state, job=fingerprint(self.job), parts={"轴":{}})
        write(self.root/"task.json", self.job)
        write(self.root/"progress.json", state)
        write(self.root/"轴.audit.json", dict(proofs={}))
        with patch.object(project, "run", return_value={}) as run:
            self.assertEqual(project.repair(self.job,self.root,None,None)["copied"],["轴"])
            changed = dict(self.job,master=dict(D=550,t=3))
            self.assertEqual(project.repair(changed,self.root,None,None)["copied"],[])
            self.path.write_bytes(b"manual")
            self.assertRaises(SWError,project.repair,self.job,self.root,None,None)
            self.assertEqual(run.call_count,2)

    def test_drift(self):
        p,j = resolve(self.job)
        write(self.root/"manifest.json",dict(sources=self.files, derived={}, parameters=p,
                     template=fingerprint(self.job["template"]),resolved=fingerprint(j)))
        self.assertFalse(stale(self.root,self.job)["stale"])
        self.assertTrue(stale(self.root,dict(self.job,mode="strict"))["stale"])


if __name__ == "__main__":
    unittest.main()

