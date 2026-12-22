"""Regressao do layout tcp_info do Linux 6.8 (include/uapi/linux/tcp.h)."""

import struct
import unittest

from cwnd_monitor import decode_tcp_info, check_reference


class TestTcpInfo(unittest.TestCase):
    def test_distinct_fields_at_kernel_offsets(self):
        info = bytearray(128)
        info[1] = 3  # Recovery
        info[2] = 1
        for offset, value in [(16, 1448), (32, 3), (68, 160000), (72, 5000),
                              (76, 52), (80, 104), (84, 1448), (100, 7)]:
            struct.pack_into('=I', info, offset, value)
        struct.pack_into('=Q', info, 120, 123456789)
        self.assertEqual(decode_tcp_info(info), {
            'cwnd_pkts': 104, 'ssthresh_pkts': 52, 'srtt_ms': 160,
            'bytes_acked': 123456789, 'ca_state': 'Recovery',
            'total_retrans': 7, 'rto_retransmits': 1, 'lost_pkts': 3, 'snd_mss': 1448,
        })

    def test_ss_detects_wrong_cwnd(self):
        reference = {'cwnd': '104', 'ssthresh': '52', 'rtt': '160/5', 'mss': '1448'}
        row = {'cwnd_pkts': 104, 'ssthresh_pkts': 52, 'srtt_ms': 160, 'snd_mss': 1448}
        self.assertEqual(check_reference(row, reference, row), set(row))
        wrong = dict(row, cwnd_pkts=1448)
        with self.assertRaisesRegex(RuntimeError, 'cwnd_pkts'):
            check_reference(wrong, reference, wrong)


if __name__ == '__main__':
    unittest.main()
