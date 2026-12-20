"""Tabella di sistema HFDL (stazioni di terra con coordinate e frequenze assegnate in kHz).
Dati dal file systable.conf (versione 52) del progetto dumphfdl (Tomasz Lemiech, GPL-3): sono fatti pubblici
della rete HFDL e possono cambiare nel tempo (le stazioni trasmettono la tabella corrente, vedi "tabella di sistema vN" negli SPDU)."""

SYSTABLE_VERSION = 52

# id: (nome, latitudine, longitudine, [frequenze kHz])
SYSTABLE = {
    1: ('San Francisco, California', 38.3846, -121.7596, [21934, 17919, 13276, 11327, 10081, 8927, 6559, 5508]),
    2: ('Molokai, Hawaii', 21.1844, -157.1868, [21937, 17919, 13324, 13312, 13276, 11348, 11312, 10027, 8936, 8912, 6565, 5514]),
    3: ('Reykjavik, Iceland', 63.8472, -22.4558, [17985, 15025, 11184, 8977, 6712, 5720, 3900]),
    4: ('Riverhead, New York', 40.8819, -72.6376, [21931, 17919, 13276, 11387, 8912, 6661, 5652]),
    5: ('Auckland, New Zealand', -37.0158, 174.8096, [17916, 13351, 10084, 8921, 6535, 5583]),
    6: ('Hat Yai, Thailand', 6.9375, 100.3885, [21949, 17928, 13270, 10066, 8825, 6535, 5655]),
    7: ('Shannon, Ireland', 52.7441, -8.9268, [11384, 10081, 8942, 8843, 6532, 5547, 3455, 2998]),
    8: ('Johannesburg, South Africa', -26.1297, 28.2061, [21949, 17922, 13321, 11321, 8834, 5529, 4681, 3016]),
    9: ('Barrow, Alaska', 71.2585, -156.5774, [21937, 21928, 17934, 17919, 11354, 10093, 10027, 8936, 8927, 6646, 5544, 5538, 5529, 4687, 4654, 3497, 3007, 2992, 2944]),
    10: ('Muan, South Korea', 35.0324, 126.2386, [21931, 17958, 13342, 10060, 8939, 6619, 5502, 2941]),
    11: ('Albrook, Panama', 9.0847, -79.374, [17901, 13264, 10063, 8894, 6589, 5589]),
    13: ('Santa Cruz, Bolivia', -17.6712, -63.1571, [21997, 17916, 13315, 11318, 8957, 6628, 4660]),
    14: ('Krasnoyarsk, Russia', 56.1526, 92.5833, [21990, 17912, 13321, 10087, 8886, 6596, 5622]),
    15: ('Al Muharraq, Bahrain', 26.3085, 50.4723, [21982, 17967, 13312, 10030, 8885, 6646, 5544, 2986]),
    16: ('Agana, Guam', 13.4888, 144.8282, [21928, 17919, 13312, 11306, 8927, 6652, 5451]),
    17: ('Canarias, Spain', 27.9609, -15.4056, [21955, 17928, 13303, 11348, 8948, 6529]),
}
