"""Boundary checks for the ordinary frontend upload controls."""

import json
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_normal_mail_and_slack_uploads_stop_above_50_mib():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required for the actual frontend source validation")
    script = r"""
import assert from 'node:assert/strict';
import fs from 'node:fs';
const root = process.argv[1];
const store = fs.readFileSync(root + '/mailhub_campus_web/frontend/src/context/StoreContext.jsx', 'utf8');
const body = store.match(/const uploadAttachments = useCallback\(async \(files\) => \{([\s\S]*?)\n  \}, \[\]\);/)[1];
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const upload = new AsyncFunction('files', 'api', 'setError', 'setIsSyncing', 'TEACHER_MODE', body);
let calls = 0;
const api = {uploadFiles: async () => { calls++; return {files:['uploaded']}; }};
const limit = 50 * 1024 * 1024;
assert.deepEqual(await upload([{size:limit}], api, ()=>{}, ()=>{}, true), ['uploaded']);
assert.equal(calls, 1);
await assert.rejects(upload([{size:limit+1}], api, ()=>{}, ()=>{}, true), /50 MiB/);
assert.equal(calls, 1);
const slackSource = fs.readFileSync(root + '/teamchat_campus_web/frontend/src/utils/fileHandler.js', 'utf8');
const isolatedSlackSource = slackSource.replace(/import \{ TEACHER_MODE \} from [^;]+;/, 'const TEACHER_MODE = true;');
const slack = await import('data:text/javascript;base64,' + Buffer.from(isolatedSlackSource).toString('base64'));
assert.equal(slack.validateFile({size:limit,name:'fixture.pdf',type:'application/pdf'}).valid, true);
assert.equal(slack.validateFile({size:limit+1,name:'fixture.pdf',type:'application/pdf'}).valid, false);
console.log(JSON.stringify({mail:true,slack:true,boundaryBytes:limit}));
"""
    result = subprocess.run(
        [node, "--input-type=module", "-e", script, str(ROOT)],
        text=True,
        capture_output=True,
        check=True,
        timeout=30,
    )
    assert json.loads(result.stdout)["boundaryBytes"] == 50 * 1024 * 1024
