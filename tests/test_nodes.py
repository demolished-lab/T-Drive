import os, threading
import pytest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from tdrive.nodes import NodeAgent, NodeRegistry

TOKEN = 'test-node-secret-which-is-long-enough-12345'

def test_agent_auth_and_info():
    server = NodeAgent(TOKEN).server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    base = f'http://127.0.0.1:{server.server_address[1]}'
    try:
        with pytest.raises(HTTPError) as err: urlopen(base + '/v1/health')
        assert err.value.code == 401
        req = Request(base + '/v1/info', headers={'Authorization': 'Bearer ' + TOKEN})
        import json
        with urlopen(req) as response: data = json.load(response)
        assert data['ok'] is True and 'hardware' in data
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)

def test_registry_rejects_plaintext_remote_and_checks(monkeypatch, tmp_path):
    reg = NodeRegistry(tmp_path)
    with pytest.raises(ValueError): reg.add('remote', 'http://192.0.2.10:8790')
    reg.add('local', 'http://127.0.0.1:8790', 'TD_TEST_NODE_TOKEN')
    assert reg.list()[0]['name'] == 'local'
    monkeypatch.setenv('TD_TEST_NODE_TOKEN', TOKEN)
    # An unstarted local endpoint fails cleanly, not with a raw urllib exception.
    with pytest.raises(RuntimeError): reg.check('local', timeout=0.2)

def test_agent_requires_tls_for_external_bind():
    with pytest.raises(ValueError): NodeAgent(TOKEN).server(host='0.0.0.0', port=0)

def test_short_token_rejected():
    with pytest.raises(ValueError): NodeAgent('short')

def test_authenticated_remote_static_deployment(monkeypatch, tmp_path):
    source = tmp_path / 'site'
    source.mkdir(); (source / 'index.html').write_text('<h1>Hello remote</h1>', encoding='utf-8')
    remote_workspace = tmp_path / 'remote'
    server = NodeAgent(TOKEN).server(port=0, workspace=remote_workspace)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        reg = NodeRegistry(tmp_path / 'controller')
        monkeypatch.setenv('TD_TEST_NODE_TOKEN', TOKEN)
        reg.add('worker', f'http://127.0.0.1:{server.server_address[1]}', 'TD_TEST_NODE_TOKEN')
        result = reg.deploy_static('worker', 'site', source, timeout=10)
        assert result['ok'] is True
        deployed = remote_workspace / '.tdrive-infrastructure' / 'apps' / 'site' / 'public' / 'index.html'
        assert deployed.read_text(encoding='utf-8') == '<h1>Hello remote</h1>'
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)


def test_agent_rejects_unauthorized_deployment(tmp_path):
    import io, zipfile
    server = NodeAgent(TOKEN).server(port=0, workspace=tmp_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as zf: zf.writestr('index.html', 'x')
        req = Request(f'http://127.0.0.1:{server.server_address[1]}/v1/deploy/static/x',
                      data=data.getvalue(), headers={'Content-Type':'application/zip'}, method='POST')
        with pytest.raises(HTTPError) as err: urlopen(req)
        assert err.value.code == 401
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)


def test_remote_container_lifecycle(monkeypatch, tmp_path):
    import json, subprocess
    from tdrive import containers

    def fake_run(cmd, **kwargs):
        if cmd[1] == 'run':
            return subprocess.CompletedProcess(cmd, 0, 'remote-container-id\n', '')
        if cmd[1] == 'ps':
            return subprocess.CompletedProcess(cmd, 0, json.dumps({'ID':'remote-container-id','Names':'demo','Image':'nginx:alpine','State':'running'})+'\n', '')
        if cmd[1] == 'inspect':
            return subprocess.CompletedProcess(cmd, 0, json.dumps([{'Id':'remote-container-id','State':{'Status':'running','Running':True},'RestartCount':0}]), '')
        return subprocess.CompletedProcess(cmd, 0, 'ok\n', '')

    monkeypatch.setattr(containers.shutil, 'which', lambda name: '/usr/bin/docker')
    monkeypatch.setattr(containers.subprocess, 'run', fake_run)
    server = NodeAgent(TOKEN).server(port=0, workspace=tmp_path / 'remote')
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        reg = NodeRegistry(tmp_path / 'controller')
        monkeypatch.setenv('TD_TEST_NODE_TOKEN', TOKEN)
        reg.add('worker', f'http://127.0.0.1:{server.server_address[1]}', 'TD_TEST_NODE_TOKEN')
        result = reg.deploy_container('worker', 'demo', 'nginx:alpine', ports=['8088:80'], memory='512m', cpus=1.0)
        assert result['ok'] is True
        assert result['container']['name'] == 'demo'
        rows = reg.remote_containers('worker')
        assert rows[0]['name'] == 'demo'
        assert reg.remote_container_inspect('worker', 'demo')['running'] is True
        stopped = reg.remote_container_stop('worker', 'demo')
        assert stopped['stopped'] is True
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)


def test_remote_container_endpoint_rejects_unsupported_fields(tmp_path):
    import json
    server = NodeAgent(TOKEN).server(port=0, workspace=tmp_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        body = json.dumps({'name':'bad','image':'nginx','command':['sh','-c','id']}).encode()
        req = Request(f'http://127.0.0.1:{server.server_address[1]}/v1/containers/run', data=body,
                      headers={'Authorization':'Bearer '+TOKEN, 'Content-Type':'application/json'}, method='POST')
        with pytest.raises(HTTPError) as err: urlopen(req)
        assert err.value.code == 400
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)
