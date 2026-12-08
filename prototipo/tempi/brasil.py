"""Calendário do Brasil: feriados, dias úteis e as datas que movem o dinheiro das pessoas.

Tudo é calculado aqui, sem chamar API: o servidor do piloto não depende de rede para prever.

Feriados: os nacionais (Lei 662/1949 e seguintes) mais os dias em que os bancos não abrem
(Carnaval e Corpus Christi), porque o que importa para a previsão é quando o dinheiro cai.
Feriados estaduais e municipais ficam de fora: o piloto não sabe onde a pessoa mora.

13º salário (Lei 4.749/1965): a 1ª parcela, metade do salário, sai até 30 de novembro; a 2ª,
com os descontos, até 20 de dezembro. Aposentados do INSS recebem em outra época (nos últimos
anos, antecipado para abril e maio), então não entram nessa regra.
"""

from datetime import date, timedelta
from functools import lru_cache

NOVEMBRO, DEZEMBRO = 10, 11  # meses do ano contados de 0 (0 = janeiro), como mes_calendario_0
DECIMO_TERCEIRO = {NOVEMBRO: (30, 0.5), DEZEMBRO: (20, 0.5)}  # mês: (pago até o dia, fração do salário)

_FIXOS = (
    (1, 1, "Confraternização Universal"),
    (4, 21, "Tiradentes"),
    (5, 1, "Dia do Trabalho"),
    (9, 7, "Independência do Brasil"),
    (10, 12, "Nossa Senhora Aparecida"),
    (11, 2, "Finados"),
    (11, 15, "Proclamação da República"),
    (12, 25, "Natal"),
)


def pascoa(ano: int) -> date:
    """Domingo de Páscoa (algoritmo de Meeus/Jones/Butcher, calendário gregoriano)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    mes = (h + l_ - 7 * m + 114) // 31
    dia = (h + l_ - 7 * m + 114) % 31 + 1
    return date(ano, mes, dia)


@lru_cache(maxsize=64)
def feriados(ano: int) -> dict:
    """{data: nome} dos dias sem expediente bancário no país inteiro."""
    out = {date(ano, m, d): nome for m, d, nome in _FIXOS}
    if ano >= 2024:  # Lei 14.759/2023
        out[date(ano, 11, 20)] = "Dia Nacional de Zumbi e da Consciência Negra"
    p = pascoa(ano)
    out[p - timedelta(days=48)] = "Carnaval (segunda-feira)"
    out[p - timedelta(days=47)] = "Carnaval (terça-feira)"
    out[p - timedelta(days=2)] = "Sexta-feira da Paixão"
    out[p + timedelta(days=60)] = "Corpus Christi"
    return out


def eh_dia_util(d: date) -> bool:
    return d.weekday() < 5 and d not in feriados(d.year)


def proximo_dia_util(d: date) -> date:
    """O próprio dia, se for útil; senão o próximo. É quando cai um pagamento marcado para d."""
    while not eh_dia_util(d):
        d += timedelta(days=1)
    return d


def somar_dias_uteis(d: date, k: int) -> date:
    """O k-ésimo dia útil depois de d (k >= 0; k = 0 devolve o próximo dia útil a partir de d)."""
    d = proximo_dia_util(d)
    for _ in range(k):
        d = proximo_dia_util(d + timedelta(days=1))
    return d


def dia_util_do_mes(ano: int, mes: int, n: int) -> date:
    """O n-ésimo dia útil do mês (n >= 1). Ex.: o 5º dia útil, prazo do salário (CLT, art. 459)."""
    if n < 1:
        raise ValueError("n começa em 1")
    return somar_dias_uteis(date(ano, mes, 1), n - 1)


def dias_uteis_ate(d: date) -> int:
    """Quantos dias úteis o mês de d já teve até d, inclusive."""
    return sum(eh_dia_util(date(d.year, d.month, k)) for k in range(1, d.day + 1))
