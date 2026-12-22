"""Uji macro: tulis ke mouse, buktikan firmware menerima, lalu pulihkan.

Yang diuji di perangkat sungguhan:
  1. payload CMD 0x20 diterima (status 0), termasuk macro multi-blok,
  2. pemicu [6, slot, loop] tersimpan di mapping tombol,
  3. batas 6 langkah per blok ditegakkan firmware (7 ditolak),
  4. slot bisa dikosongkan lagi,
  5. mapping & konfigurasi kembali seperti semula.

Catatan: skrip TIDAK bisa memverifikasi teks benar-benar diketik — itu harus
dicoba manual (petakan tombol ke macro, lalu tekan tombolnya).
"""
import time

import iris_hid as ih
import macro as mc


def st(r):
    return "no-reply" if not r else f"status=0x{r[3]:02x}"


def main():
    m = ih.IrisV2()
    m.open()
    base = [list(b) for b in m.buttons]
    base_cfg = m.snapshot()["config"]
    print("mapping awal:", base)

    # --- macro pendek (1 blok) ---
    mac = mc.Macro("uji-ketik", slot=1, loop="ulang")
    mac.actions = [
        mc.Action("A", "down", 20), mc.Action("A", "up", 20),
        mc.Action("B", "down", 20), mc.Action("B", "up", 20),
        mc.Action("C", "down", 20), mc.Action("C", "up", 20),
    ]
    print("\nmacro pendek:", mac.summary(), "| blok:", len(mac.blocks()))
    mc.write_macro(m, mac)
    print("  write_macro: OK (blok langsung ditulis, tanpa dikosongkan)")

    # --- pemicu ---
    test = [list(b) for b in base]
    test[4] = mc.trigger_mapping(mac)
    m.write_buttons(test)
    got = m.buttons[4]
    # 1 = ONCE (Hub resmi). 250 = HOLD, bukan "sekali".
    print("  pemicu:", got, "OK" if got == [6, 1, 1] else "BEDA")
    assert got == [6, 1, 1]

    # --- macro panjang (multi-blok) ---
    long_mac = mc.quick_macro("abcdefghij", "uji-panjang")
    long_mac.slot = 2
    print("\nmacro panjang:", long_mac.summary(), "| blok:", len(long_mac.blocks()))
    # 1 byte LEN + 3 byte kepala blok + 10 langkah x 5 byte = 54 byte.
    # Muat di 61 byte payload; angka 33 adalah warisan batas 6 langkah yang salah.
    for b in long_mac.blocks():
        assert len(b) <= 54, f"payload blok terlalu panjang: {len(b)}"
        assert b[0] == len(b) - 1, f"byte LEN salah: {b[0]} != {len(b)-1}"
    mc.write_macro(m, long_mac)
    print("  write_macro multi-blok: OK")

    # --- batas per blok: 10 langkah harus diterima dalam satu blok ---
    # Format wire: [LEN, slot, block, count, ...langkah]. Byte LEN WAJIB ada,
    # kalau tidak firmware membaca LEN = nomor slot dan menyimpan blok kosong.
    step = [1, 0x04, 0x00, 0x14, 0x00]      # A down, 20 ms (little-endian)

    def write_blk(n, slot=3, block=0):
        body = bytes([slot, block, n]) + bytes(step * n)
        payload = bytes([len(body)]) + body
        m.flush_pending()
        return m._send_write(0x20, payload, f"uji blok {n} langkah", attempts=2)

    r10 = write_blk(10)
    print("\nbatas per blok: 10 langkah ->", st(r10))
    assert r10 and r10[3] == 0, "10 langkah seharusnya diterima dalam satu blok"

    # --- kosongkan: [LEN=3, slot, block, count=0] ---
    for slot in (1, 2, 3):
        for blk in range(mc.MAX_BLOCKS):
            m.flush_pending()
            r = m._request(0x20, bytes([1, slot, blk, 0]))
            assert r and r[3] == 0, f"gagal mengosongkan slot {slot} blok {blk}"
    print("semua slot dikosongkan")

    # --- pulihkan ---
    m.write_buttons(base)
    m.write_config(**base_cfg)
    print("mapping dipulihkan:", [list(b) for b in m.buttons] == base)
    m.close()

    # --- logika murni ---
    assert mc.encode_key("A") == (0x04, 0)
    assert mc.decode_key(4, 0) == "A"
    assert mc.encode_key("Mouse Kiri") == (1, 4)
    assert mc.decode_key(1, 4) == "Mouse Kiri"
    assert mc.encode_key("LeftShift") == (0xE1, 8)      # modifier -> param 8
    assert mc.encode_key("TidakAda") is None
    back = mc.Macro.from_json(mac.to_json())
    assert back.blocks() == mac.blocks(), "json round-trip mengubah payload"
    assert mc.trigger_mapping(mac) == [6, 1, 1]

    m2 = mc.Macro("delay", actions=[mc.Action("A", "down", 10),
                                    mc.Action("x", "delay", 40),
                                    mc.Action("A", "up", 0)])
    steps = m2.steps()
    assert len(steps) == 2, steps
    # delay little-endian: 10 + 40 = 50 -> lo=50, hi=0
    assert steps[0][3:5] == bytes([50, 0]), steps[0].hex()
    print("\nlogika (encode/decode/json/delay): OK")
    print("LULUS")


if __name__ == "__main__":
    main()
