"""Read-only loopback viewer for opt-in experiment traces."""
import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


def handler(directory):
    class Viewer(BaseHTTPRequestHandler):
        def do_GET(self):
            url=urlsplit(self.path)
            mime='application/json; charset=utf-8'
            try:
                if url.path=='/':
                    data=Path(__file__).with_name('dashboard.html').read_bytes()
                    mime='text/html; charset=utf-8'
                elif url.path=='/runs':
                    runs=[]
                    for file in directory.glob('*.jsonl'):
                        if re.fullmatch(r'[a-f0-9-]{36}',file.stem):
                            with file.open(encoding='utf-8') as stream:
                                try: first=json.loads(stream.readline())
                                except ValueError:continue
                            runs.append(dict(id=file.stem,start=first['time'],task=first['task'],method=first['method']))
                    data=json.dumps(sorted(runs,key=lambda row:row['start'],reverse=True)).encode()
                elif re.fullmatch(r'/events/[a-f0-9-]{36}',url.path):
                    offset=int(parse_qs(url.query).get('offset',['0'])[0])
                    if offset<0:raise ValueError()
                    with (directory/(url.path.split('/')[-1]+'.jsonl')).open('rb') as stream:
                        stream.seek(offset)
                        events=[]
                        for _ in range(128):
                            line=stream.readline()
                            if not line.endswith(b'\n'):break
                            events.append(json.loads(line))
                            offset=stream.tell()
                    data=json.dumps(dict(offset=offset,events=events)).encode()
                elif re.fullmatch(r'/graph/[a-f0-9]{64}',url.path):
                    data=(directory/(url.path.split('/')[-1]+'.graph.json')).read_bytes()
                else:
                    self.send_error(404)
                    return
            except (KeyError,ValueError,FileNotFoundError):
                self.send_error(400)
                return
            self.send_response(200)
            self.send_header('Content-Type',mime)
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self,*args):pass
    return Viewer


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--directory',type=Path,default=Path('artifacts/live'))
    parser.add_argument('--port',type=int,default=8765)
    options=parser.parse_args()
    options.directory.mkdir(parents=True,exist_ok=True)
    ThreadingHTTPServer(('127.0.0.1',options.port),handler(options.directory)).serve_forever()
