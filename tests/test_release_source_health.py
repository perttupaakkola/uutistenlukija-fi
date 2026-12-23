"""Private health observations preserve the pre-existing scheduler/JSON contract."""
import contextlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from news_mvp import live
from news_mvp.discovery import SOURCE_HEALTH
from ops import release,run_released


class PrivateSourceHealth(unittest.TestCase):
    def test_telemetry_never_changes_the_scheduler_return_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'health.json'
            def tick(config):
                SOURCE_HEALTH.update({'one':True,'two':False})
                return {'status':'idle','publications':1}
            with patch.object(live,'_live_tick',new=tick),patch.object(live,'schedule_prompt_resume',return_value=None), \
                    patch.dict(os.environ,{'UUTIS_SOURCE_HEALTH_RECEIPT':str(path)}):
                self.assertEqual(live.live_tick('unused'),{'status':'idle','publications':1})
            self.assertEqual(json.loads(path.read_text()),{'one':True,'two':False})

    def test_runner_retains_private_observation_without_reformatting_stdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);repo=base/'source';repo.mkdir()
            for args in (('init','-q'),('config','user.email','x@y.invalid'),('config','user.name','Test')):release.git(repo,*args)
            (repo/'news_mvp').mkdir();(repo/'news_mvp/__init__.py').write_text('')
            (repo/'news_mvp/__main__.py').write_text("import json,os\nfrom pathlib import Path\n"
                "p=os.environ.get('UUTIS_SOURCE_HEALTH_RECEIPT')\n"
                "if p:Path(p).write_text(json.dumps({'one':True,'two':False}))\n"
                "os.write(1,b'{\\n  \\\"status\\\": \\\"idle\\\"\\n}\\n')\n")
            release.git(repo,'add','.');release.git(repo,'commit','-qm','fixture')
            config=base/'config.json';config.write_text(json.dumps({'state_dir':str(base/'state'),'output_dir':str(base/'out')}))
            policy=base/'policy';policy.write_text('{}');root=base/'releases'
            target=release.create(repo,'HEAD',root,config,policy);self.addCleanup(lambda:release.thaw_remove(root));release.switch(root,target)
            done=subprocess.run([release.PYTHON,'-B',str(Path(run_released.__file__).resolve()),'--root',str(root)],capture_output=True)
            self.assertEqual(done.returncode,0,done.stderr)
            self.assertEqual(done.stdout,b'{\n  "status": "idle"\n}\n')
            receipt=json.loads(next((root/'ticks').glob('*.json')).read_text())
            self.assertEqual(receipt['result']['source_health'],{'one':True,'two':False})
            self.assertEqual(list((root/'observations').iterdir()),[])
