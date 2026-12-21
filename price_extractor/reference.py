# Gabarito independente de preços conferidos no PDF, incluindo erratas.
UPHOLSTERY={
'JAT-01':[9870,10540,11620,12380,15900],
'JAT-02':[12950,1389,15210,16240,20850],
'JAT-03':[17480,18750,20530,21920,28140],
'CAM-01':[4290,4580,5040,None,7940],
'ING-01':[3690,3940,4340,4630,5950],
'ING-02':[3150,3360,3700,3950,5080],
'ARO-01':[6120,6540,7200,7690,9880],
'IPE-01':[5980,6390,7040,7510,None],
'IPE-02':[4870,5200,5730,6110,7860],
'IPE-03':[6640,7090,7810,8340,10720],
'IPE-04':[2380,2540,2800,2990,3840],
'PER-01':[8640,9230,10170,10860,13960],
'PER-02':[10980,11730,12920,13800,17730],
'SEI-01':[1240,1320,1460,1560,2010],
'SEI-02':[1690,1800,1990,2120,2730],
'JUC-01':[5290,5640,6180,None,7350],
}
CARDS={
'BAS-180':{'Freijó':6850,'Nogueira':7320,'Laca off-white':6240},
'BAS-220':{'Freijó':8190,'Nogueira':8760,'Laca off-white':7450},
'SAL-01':{'Freijó, tecido Grade 1':1890,'Freijó, tecido Grade 2':2040,'Freijó, couro':2380,
          'Nogueira, tecido Grade 1':1990,'Nogueira, tecido Grade 2':2140,'Nogueira, couro':2480},
'QUA-45':{'Mármore branco':2480,'Mármore Marquina':2690,'Travertino':2350},
'ALE-65':{'Freijó':1390,'Preto fosco':1480},
'ALE-75':{'Freijó':1720,'Preto fosco':1560},
'ARD-160':{'Freijó':5980,'Nogueira':6420,'Laca colorida':None},
'CAL-01':{'Freijó':3780,'Travertino':4250}
}


from decimal import Decimal
from .model import GRADES
from .errors import ValidationError


def verify_fixture(rows):
    """Compara chaves e preços da amostra conhecida sem alterar resultados."""
    expected={}
    for code, values in UPHOLSTERY.items():
        for finish, value in zip(GRADES, values):
            expected[(code,finish,"2027-01-04")]=value
    for code, values in CARDS.items():
        for finish, value in values.items():
            expected[(code,finish,"2027-01-04")]=value
    expected[("ALE-65","Freijó","2027-02-01")]=1650
    actual={(r["codigo"],r["acabamento"],r["inicio"]):None if r["preco"] is None else Decimal(r["preco"]) for r in rows}
    differences=[key for key in expected.keys() | actual.keys() if key not in expected or key not in actual or expected[key]!=actual[key]]
    if differences or len(rows)!=len(expected):
        raise ValidationError(f"Gabarito da amostra divergiu: {len(differences)} chave(s)/preço(s). Exemplos: {sorted(differences)[:3]}. Não sobrescrever; conferir PDF/OCR.")
