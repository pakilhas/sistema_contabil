"""Script CLI para importar a planilha original CONTROLE EMPRESAS.xlsx."""

import argparse
from datetime import date
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.core.database import SessionLocal
from backend.services.excel_service import importar_planilha_excel


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa planilha CONTROLE EMPRESAS.xlsx para o banco.")
    parser.add_argument(
        "--arquivo",
        default=str(ROOT_DIR / "CONTROLE EMPRESAS.xlsx"),
        help="Caminho para o arquivo .xlsx",
    )
    parser.add_argument("--mes", type=int, default=date.today().month, help="Mês de referência (1-12)")
    parser.add_argument("--ano", type=int, default=date.today().year, help="Ano de referência (ex: 2026)")
    args = parser.parse_args()

    path = Path(args.arquivo)
    if not path.exists():
        print(f"Erro: arquivo não encontrado em {path}")
        sys.exit(1)

    with SessionLocal() as db:
        relatorio = importar_planilha_excel(
            db=db,
            file_bytes=path.read_bytes(),
            mes=args.mes,
            ano=args.ano,
            usuario=None,
        )

    print("=== Relatório de Importação ===")
    print(f"Empresas criadas:     {relatorio.empresas_criadas}")
    print(f"Empresas atualizadas: {relatorio.empresas_atualizadas}")
    print(f"Competências salvas:  {relatorio.competencias_salvas}")
    print(f"Campos registrados:   {relatorio.campos_registrados}")
    print(f"Linhas ignoradas:     {relatorio.linhas_ignoradas}")
    if relatorio.inconsistencias:
        print("\nInconsistências:")
        for inc in relatorio.inconsistencias:
            print(" -", inc)


if __name__ == "__main__":
    main()
