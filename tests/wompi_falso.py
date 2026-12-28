"""Un Wompi de mentira. Firma y verifica por su cuenta, sin usar el código de la tienda."""
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

LLAVES = {'WOMPI_PUBLIC_KEY': 'pub_test_x', 'WOMPI_PRIVATE_KEY': 'prv_test_x', 'WOMPI_INTEGRITY_SECRET': 'test_integrity_x', 'WOMPI_EVENTS_SECRET': 'test_events_x'}


def sha(*parts):
    return hashlib.sha256(''.join(map(str, parts)).encode()).hexdigest()


class WompiFalso:
    def __init__(self):
        self.pagos, self.caido, self.consultas = [], False, 0
        falso = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def responder(self, status, body, kind='application/json', **headers):
                data = body.encode()
                self.send_response(status)
                for name, value in {'Content-Type': f'{kind}; charset=utf-8', 'Content-Length': len(data), **headers}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                url = urlparse(self.path)
                query = {key: values[0] for key, values in parse_qs(url.query).items()}
                if url.path == '/falso/v1/transactions':
                    falso.consultas += 1
                    if falso.caido:
                        return self.responder(500, 'caído')
                    if self.headers['Authorization'] != f"Bearer {LLAVES['WOMPI_PRIVATE_KEY']}":
                        return self.responder(404, '{}')
                    return self.responder(200, json.dumps({'data': [p for p in falso.pagos if p['reference'] == query['reference']]}))
                if url.path == '/falso/p/':
                    if not falso.firma_valida(query):
                        return self.responder(400, 'La firma es inválida')
                    links = ''.join(f'<p><a href="/falso/pagar?{url.query}&resultado={r}">{r}</a></p>' for r in ('APPROVED', 'DECLINED', 'PENDING'))
                    return self.responder(200, f"<h1>Wompi de mentira</h1><p>{query['amount-in-cents']}</p>{links}", 'text/html')
                if url.path == '/falso/pagar':
                    pago = falso.pagar(query['reference'], int(query['amount-in-cents']), query['resultado'])
                    return self.responder(302, '', Location=f"{query['redirect-url']}?id={pago['id']}")
                self.responder(404, '{}')

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.server.server_port}/falso'
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def firma_valida(self, query):
        return query['public-key'] == LLAVES['WOMPI_PUBLIC_KEY'] and query['signature:integrity'] == sha(
            query['reference'], query['amount-in-cents'], query['currency'], query['expiration-time'], LLAVES['WOMPI_INTEGRITY_SECRET'])

    def pagar(self, reference, amount, status='APPROVED', method='CARD', **extra):
        pago = {'id': f'11-{len(self.pagos) + 1}', 'reference': reference, 'status': status, 'amount_in_cents': amount, 'currency': 'COP',
                'payment_method_type': method, 'customer_email': 'pagador@correo.test', **extra}
        self.pagos.append(pago)
        return pago

    @staticmethod
    def aviso(pago, **extra):
        secret = LLAVES['WOMPI_EVENTS_SECRET']
        return {'event': 'transaction.updated', 'environment': 'test', 'timestamp': 1530291411, 'data': {'transaction': dict(pago)}, 'signature': {
            'properties': ['transaction.id', 'transaction.status', 'transaction.amount_in_cents'],
            'checksum': sha(pago['id'], pago['status'], pago['amount_in_cents'], 1530291411, secret).upper()}, **extra}
