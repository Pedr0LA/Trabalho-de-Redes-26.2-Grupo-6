#!/usr/bin/env python3
"""Amostra TCP_INFO via NETLINK_SOCK_DIAG dentro do emissor do Mininet.

Mantem as sete colunas do enunciado e acrescenta o estado de congestionamento,
retransmissoes, MSS e duracao da consulta. Nao precisa iniciar `ss` a cada 10 ms.
Layouts: include/uapi/linux/inet_diag.h e include/uapi/linux/tcp.h do Linux.
"""

import argparse
import csv
import socket
import struct
import signal
import re
import subprocess
import time

COLLECTOR_SCHEMA = 2
NETLINK_SOCK_DIAG = 4
SOCK_DIAG_BY_FAMILY = 20
INET_DIAG_INFO = 2
INET_DIAG_CONG = 4
NLMSG_DONE = 3
NLMSG_ERROR = 2
CA_STATES = ('Open', 'Disorder', 'CWR', 'Recovery', 'Loss')

FIELDS = ['t_s', 'flow_id', 'cc', 'cwnd_pkts', 'ssthresh_pkts', 'srtt_ms',
          'bytes_acked', 'ca_state', 'total_retrans', 'rto_retransmits', 'lost_pkts',
          'snd_mss', 'query_ms']


def decode_tcp_info(info):
    # O prefixo de tcp_info tem 8 bytes, depois 24 u32 e 3 u64.
    # Campos posteriores podem variar por versao de kernel.
    if len(info) < 128:
        raise RuntimeError('TCP_INFO sem bytes_acked; use Ubuntu 24.04')
    names = ('rto ato snd_mss rcv_mss unacked sacked lost retrans fackets '
             'last_data_sent last_ack_sent last_data_recv last_ack_recv '
             'pmtu rcv_ssthresh rtt rttvar snd_ssthresh snd_cwnd advmss '
             'reordering rcv_rtt rcv_space total_retrans').split()
    v = dict(zip(names, struct.unpack_from('=24I', info, 8)))
    state = info[1]
    if state >= len(CA_STATES):
        raise RuntimeError(f'Estado TCP desconhecido: {state}')
    return dict(cwnd_pkts=v['snd_cwnd'], ssthresh_pkts=v['snd_ssthresh'], srtt_ms=v['rtt'] / 1000,
                bytes_acked=struct.unpack_from('=Q', info, 120)[0],
                ca_state=CA_STATES[state], total_retrans=v['total_retrans'],
                rto_retransmits=info[2], lost_pkts=v['lost'], snd_mss=v['snd_mss'])


def ss_reference(dst, sport):
    """Consulta independente para detectar erros de decodificacao do TCP_INFO."""
    result = subprocess.run(['ss', '-tin', 'state', 'established', 'dst', dst],
                            check=True, capture_output=True, text=True, timeout=2)
    lines = result.stdout.splitlines()
    for i, line in enumerate(lines[:-1]):
        if not line or line[0].isspace():
            continue
        addresses = [s for s in line.split()[:5] if ':' in s]
        if addresses and addresses[0].rsplit(':', 1)[-1] == str(sport):
            return dict(re.findall(r'(\w+):(\S+)', lines[i + 1]))
    return {}


def check_reference(before, reference, after):
    """Compara campos que permaneceram estaveis durante a consulta ao ss."""
    checked = set()
    if after is None:
        return checked
    for field, key in [('cwnd_pkts', 'cwnd'), ('ssthresh_pkts', 'ssthresh'), ('snd_mss', 'mss')]:
        if key in reference and before[field] == after[field]:
            if int(reference[key]) != before[field]:
                raise RuntimeError(f'TCP_INFO divergente de ss: {field}={before[field]}, ss={reference[key]}')
            checked.add(field)
    if 'rtt' in reference and abs(before['srtt_ms'] - after['srtt_ms']) < 1:
        rtt = float(reference['rtt'].split('/')[0])
        if not min(before['srtt_ms'], after['srtt_ms']) - 1 <= rtt <= max(before['srtt_ms'], after['srtt_ms']) + 1:
            raise RuntimeError(f'TCP_INFO RTT divergente de ss: {before["srtt_ms"]}, ss={rtt}')
        checked.add('srtt_ms')
    return checked


def decode_socket(message, dst, sport):
    # inet_diag_msg: cabecalho de 4 bytes, inet_diag_sockid de 48,
    # cinco u32, seguido dos atributos alinhados em 4 bytes.
    if len(message) < 72 or message[0] != socket.AF_INET:
        return None
    if struct.unpack_from('!H', message, 4)[0] != sport or message[24:28] != dst:
        return None
    attrs = {}
    pos = 72
    while pos + 4 <= len(message):
        size, kind = struct.unpack_from('=HH', message, pos)
        if size < 4 or pos + size > len(message):
            raise RuntimeError('Atributo inet_diag invalido')
        attrs[kind & 0x3fff] = message[pos + 4:pos + size]
        pos += (size + 3) & ~3
    if INET_DIAG_INFO not in attrs or INET_DIAG_CONG not in attrs:
        raise RuntimeError('Resposta sem TCP_INFO ou algoritmo de congestionamento')
    result = decode_tcp_info(attrs[INET_DIAG_INFO])
    result['cc'] = attrs[INET_DIAG_CONG].rstrip(b'\0').decode('ascii')
    result['flow_id'] = sport
    return result


def query(sock, seq, dst, sport):
    # Solicita sockets IPv4 ESTABLISHED e os atributos INFO e CONG.
    ext = (1 << (INET_DIAG_INFO - 1)) | (1 << (INET_DIAG_CONG - 1))
    request = struct.pack('=BBBBI', socket.AF_INET, socket.IPPROTO_TCP, ext, 0, 1 << 1)
    request += bytes(40) + struct.pack('=II', 0xffffffff, 0xffffffff)
    sock.sendto(struct.pack('=IHHII', 16 + len(request), SOCK_DIAG_BY_FAMILY,
                           0x301, seq, 0) + request, (0, 0))
    result = None
    interrupted = False
    while True:
        data = sock.recv(65536)
        pos = 0
        while pos + 16 <= len(data):
            size, kind, flags, reply_seq, _ = struct.unpack_from('=IHHII', data, pos)
            if size < 16 or pos + size > len(data):
                raise RuntimeError('Mensagem netlink incompleta')
            body = data[pos + 16:pos + size]
            pos += (size + 3) & ~3
            if reply_seq != seq:
                continue
            if flags & 0x10:  # NLM_F_DUMP_INTR: descarte esta consulta, nao a rodada.
                interrupted = True
            if kind == NLMSG_DONE:
                if len(body) >= 4 and struct.unpack_from('=i', body)[0] != 0:
                    raise RuntimeError('Falha no dump netlink')
                return None if interrupted else result
            if kind == NLMSG_ERROR:
                error = struct.unpack_from('=i', body)[0]
                if error:
                    raise OSError(-error, 'NETLINK_SOCK_DIAG')
            elif kind == SOCK_DIAG_BY_FAMILY:
                row = decode_socket(body, dst, sport)
                if row is not None:
                    result = row


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--dst', required=True)
    ap.add_argument('--sport', type=int, required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--interval', type=float, default=0.01)
    ap.add_argument('--duration', type=float, required=True)
    ap.add_argument('--t0', type=float, required=True, help='referencia monotonic compartilhada')
    args = ap.parse_args()
    dst = socket.inet_aton(args.dst)
    stop = False

    def finish(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, finish)
    signal.signal(signal.SIGINT, finish)
    with socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, NETLINK_SOCK_DIAG) as sock, \
            open(args.out, 'w', newline='') as fh:
        sock.bind((0, 0))
        sock.settimeout(2)
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        tick = time.monotonic()
        deadline = tick + args.duration
        seq = 0
        checked = set()
        saw_ssthresh = False
        next_check = tick
        while not stop and time.monotonic() < deadline:
            seq += 1
            a = time.monotonic()
            row = query(sock, seq, dst, args.sport)
            b = time.monotonic()
            if row is not None:
                row['t_s'] = f'{(a + b) / 2 - args.t0:.6f}'
                row['query_ms'] = f'{(b - a) * 1000:.3f}'
                writer.writerow(row)
                # Algumas consultas de controle, apenas ate confirmar os campos.
                pending = {'cwnd_pkts', 'snd_mss', 'srtt_ms'} - checked
                if row['ssthresh_pkts'] < 65535:
                    saw_ssthresh = True
                if saw_ssthresh and 'ssthresh_pkts' not in checked:
                    pending.add('ssthresh_pkts')
                if pending and b >= next_check:
                    reference = ss_reference(args.dst, args.sport)
                    seq += 1
                    after = query(sock, seq, dst, args.sport)
                    confirmed = check_reference(row, reference, after)
                    new = confirmed - checked
                    if new:
                        print(f'TCP_INFO validado contra ss: {", ".join(sorted(new))}', flush=True)
                    checked.update(confirmed)
                    next_check = b + 1
            if seq % 100 == 0:
                fh.flush()
            tick += args.interval
            now = time.monotonic()
            if tick < now:
                # Pula os ticks perdidos sem disparar consultas em rajada.
                tick += (int((now - tick) / args.interval) + 1) * args.interval
            time.sleep(max(0, tick - now))
        if not {'cwnd_pkts', 'snd_mss', 'srtt_ms'} <= checked:
            raise RuntimeError(f'Sem confirmacao dos campos TCP_INFO contra ss: {sorted(checked)}')
        if saw_ssthresh and 'ssthresh_pkts' not in checked:
            raise RuntimeError('ssthresh observado mas nao confirmado contra ss')


if __name__ == '__main__':
    main()
