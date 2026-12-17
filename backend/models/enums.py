import enum


class RegimeEnum(str, enum.Enum):
    SIMPLES_NACIONAL = "simples_nacional"
    LUCRO_PRESUMIDO = "lucro_presumido"
    MEI = "mei"
    TERCEIRO_SETOR = "terceiro_setor"
    CONDOMINIOS = "condominios"

    @property
    def label(self) -> str:
        return REGIME_LABELS[self]

    @property
    def badge_color(self) -> str:
        return REGIME_COLORS[self]


REGIME_LABELS: dict[RegimeEnum, str] = {
    RegimeEnum.SIMPLES_NACIONAL: "Simples Nacional",
    RegimeEnum.LUCRO_PRESUMIDO: "Lucro Presumido",
    RegimeEnum.MEI: "MEI",
    RegimeEnum.TERCEIRO_SETOR: "Terceiro Setor",
    RegimeEnum.CONDOMINIOS: "Condomínios",
}

REGIME_COLORS: dict[RegimeEnum, str] = {
    RegimeEnum.SIMPLES_NACIONAL: "#2563EB",  # Azul
    RegimeEnum.LUCRO_PRESUMIDO: "#7C3AED",   # Roxo
    RegimeEnum.MEI: "#059669",               # Verde
    RegimeEnum.TERCEIRO_SETOR: "#EA580C",    # Laranja
    RegimeEnum.CONDOMINIOS: "#0891B2",       # Ciano
}

# Mapeia nomes de abas (inclusive com erro de digitação da planilha original) e textos de tributação
SHEET_TO_REGIME: dict[str, RegimeEnum] = {
    "SIMPLES NACINAL": RegimeEnum.SIMPLES_NACIONAL,
    "SIMPLES NACIONAL": RegimeEnum.SIMPLES_NACIONAL,
    "SIMPLES": RegimeEnum.SIMPLES_NACIONAL,
    "LUCRO PRESUMIDO": RegimeEnum.LUCRO_PRESUMIDO,
    "PRESUMIDO": RegimeEnum.LUCRO_PRESUMIDO,
    "MEI": RegimeEnum.MEI,
    "TERCEIRO SETOR": RegimeEnum.TERCEIRO_SETOR,
    "CONDOMINIOS": RegimeEnum.CONDOMINIOS,
    "CONDOMÍNIOS": RegimeEnum.CONDOMINIOS,
}


def normalize_regime(value: str | None) -> RegimeEnum | None:
    if not value:
        return None
    cleaned = " ".join(value.strip().upper().split())
    if cleaned in SHEET_TO_REGIME:
        return SHEET_TO_REGIME[cleaned]
    for regime in RegimeEnum:
        if cleaned == regime.value.upper():
            return regime
    return None


class StatusEmpresaEnum(str, enum.Enum):
    ATIVA = "ativa"
    INATIVA = "inativa"
    SUSPENSA = "suspensa"


class StatusCompetenciaEnum(str, enum.Enum):
    ABERTA = "aberta"
    FECHADA = "fechada"


class PerfilUsuarioEnum(str, enum.Enum):
    ADMIN = "admin"
    OPERADOR = "operador"


class TipoCampoEnum(str, enum.Enum):
    TEXTO = "texto"
    NUMERO = "numero"
    MOEDA = "moeda"
    DATA = "data"
    BOOLEANO = "booleano"
    SELECAO = "selecao"
