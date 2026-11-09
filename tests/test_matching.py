import pytest

from teleownermap.matching.names import normalize_company, normalize_person


@pytest.mark.parametrize(
    ("name", "core", "suffix"),
    [
        ("Northstar Wireless, L.L.C.", "NORTHSTAR WIRELESS", "LLC"),
        ("AT&T Mobility LLC", "ATT MOBILITY", "LLC"),
        ("The Goldman Sachs Group, Inc.", "GOLDMAN SACHS GROUP", "INC"),
        ("Example Holdings Incorporated", "EXAMPLE HOLDINGS", "INC"),
        ("U.S. Cellular Corp", "US CELLULAR", "CORP"),
        ("Smith & Co.", "SMITH", "CO"),
        ("Société Générale S.A.", "SOCIETE GENERALE", "SA"),
        ("NTT DOCOMO, INC.", "NTT DOCOMO", "INC"),
        # Native-script legal forms become their Latin equivalents, before or after the name.
        ("株式会社NTTドコモ", "NTT DOKOMO", "KK"),
        ("ПАО «МТС»", "MTS", "PAO"),
        ("中国联合网络通信集团有限公司", "ZHONG GUO LIAN HE WANG LUO TONG XIN JI TUAN", "LTD"),
        ("PT Telekomunikasi Indonesia Tbk", "TELEKOMUNIKASI INDONESIA", "PT TBK"),
        ("Kabushiki Kaisha Example", "KABUSHIKI KAISHA EXAMPLE", None),
        ("Example Kabushiki Kaisha", "EXAMPLE", "KK"),
        # A name that is only a legal form keeps it as the core rather than going empty.
        ("Inc", "INC", None),
        ("", None, None),
    ],
)
def test_normalize_company(name, core, suffix):
    assert normalize_company(name) == (core, suffix)


def test_sibling_companies_differ_only_in_suffix():
    a, b = normalize_company("Example Wireless Inc"), normalize_company("Example Wireless LLC")
    assert a[0] == b[0] and a[1] != b[1]


def test_normalize_person_keeps_latin_words_whole():
    assert normalize_person("MacIntyre, Scott C") == "MACINTYRE SCOTT C"
    assert normalize_person("Müller, Jürgen") == "MULLER JURGEN"
    assert normalize_person(None) is None
