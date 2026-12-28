"""Servidor de correo de mentira: guarda lo que recibe y rechaza lo que se le pida. Nada sale de esta máquina."""
import socketserver
import threading
from email import message_from_bytes, policy


class Sesion(socketserver.StreamRequestHandler):
    def decir(self, line):
        self.wfile.write(line.encode() + b'\r\n')

    def handle(self):
        falso = self.server.falso
        falso.conexiones += 1
        self.decir('220 falso')
        while line := self.rfile.readline():
            order = line.decode().strip()
            verb = order.split(' ')[0].upper().split(':')[0]
            if verb == 'EHLO':
                self.decir('250-falso')
                self.decir('250 AUTH PLAIN')
            elif verb == 'AUTH':
                self.decir('235 ok' if falso.acepta_clave else '535 clave mala')
            elif verb == 'RCPT' and any(address in order for address in falso.rechaza):
                self.decir('550 no existe')
            elif verb == 'DATA':
                if falso.corta:
                    return
                self.decir('354 sigue')
                data = b''
                while (part := self.rfile.readline()) != b'.\r\n':
                    data += part[1:] if part.startswith(b'..') else part
                falso.recibidos.append(message_from_bytes(data, policy=policy.default))
                self.decir('250 ok')
            elif verb == 'QUIT':
                self.decir('221 adios')
                return
            else:
                self.decir('250 ok')


class SmtpFalso:
    def __init__(self):
        self.recibidos, self.rechaza, self.acepta_clave, self.corta, self.conexiones = [], set(), True, False, 0
        self.server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), Sesion)
        self.server.daemon_threads, self.server.falso = True, self
        self.puerto = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def cerrar(self):
        self.server.shutdown()
        self.server.server_close()

    def para(self, address):
        return [mail for mail in self.recibidos if mail['To'] == address]
