"""
Cancela no Lyra as solicitações em 'Aguardando Pagamento' (waiting_payment) listadas na aba 'IMPRESSOS'
da planilha Turmas Geral (Pilares) e registra o resultado na Coluna D.

Uso:
  python LISTADOR/cancelar-impressos-aguardando-pagamento.py
  python LISTADOR/cancelar-impressos-aguardando-pagamento.py --dry-run
"""
import argparse
import importlib.util
import os
import sys
import requests

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
IMP_PATH = os.path.join(SCRIPT_DIR, "listador-impressos-aguardando-pagamento.py")
spec = importlib.util.spec_from_file_location("listador_impressos", IMP_PATH)
imp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(imp)
lst = imp.lst

OCORRENCIA_CANCELAMENTO = (
    "Solicitação cancelada devido inatividade.\n"
    "O processo seguiu para a emissão no formato digital.\n"
    "Para emissão no formato impresso, realizar nova solicitação e efetuar o pagamento correspondente à mesma."
)


def cancelar_no_lyra(solicitation_id, headers):
    url_cripto = lst.criptografar_rota(f"certificates/certificate-solicitations/{solicitation_id}/cancel")
    try:
        res = requests.put(
            url_cripto,
            headers=headers,
            json={"reason": OCORRENCIA_CANCELAMENTO},
            timeout=20,
        )
        data_json = res.json() if res.text else {}
        status_ret = (data_json.get("data") or {}).get("status")
        if res.status_code == 200 and (status_ret == "canceled" or data_json.get("code") == 200):
            return True, "Cancelado com sucesso"
        msg = data_json.get("message") or data_json.get("error") or f"HTTP {res.status_code}"
        return False, f"Erro: {str(msg)[:120]}"
    except Exception as e:
        return False, f"Erro: {str(e)[:120]}"


def main():
    parser = argparse.ArgumentParser(description="Cancela solicitações em Aguardando Pagamento da aba IMPRESSOS.")
    parser.add_argument("--dry-run", action="store_true", help="Simula sem cancelar no Lyra nem gravar na planilha.")
    args = parser.parse_args()

    print("=" * 70)
    print("🛑 CANCELAMENTO EM LOTE — ABA IMPRESSOS (WAITING_PAYMENT -> CANCELED)")
    print("=" * 70)

    res_login = requests.post(
        lst.URL_LOGIN_ESTATICA,
        json={"email": lst.EMAIL_ACESSO, "password": lst.SENHA_ACESSO},
        headers=lst.HEADERS_PADRAO,
        timeout=20,
    )
    if res_login.status_code != 200:
        print(f"❌ Falha no login Lyra ({res_login.status_code}): {res_login.text[:200]}")
        sys.exit(1)

    headers = lst.HEADERS_PADRAO.copy()
    headers["Authorization"] = res_login.json()["data"]["user"]["authorization"]

    # Carrega todas as solicitações atualmente em waiting_payment no Lyra
    itens_wp = imp.buscar_aguardando_pagamento_lyra(headers)
    print(f"📡 Carregadas {len(itens_wp)} solicitação(ões) em 'Aguardando Pagamento' no Lyra.")

    mapa_cpf_curso = {}
    mapa_cpf_lista = {}
    for it in itens_wp:
        ds = it.get("dataStudent") or {}
        dc = it.get("dataCourse") or {}
        cpf_it = "".join(ch for ch in str(ds.get("cpf") or "") if ch.isdigit()).zfill(11)
        curso_it = lst.normalizar_texto(dc.get("course") or "")
        if not cpf_it or cpf_it == "00000000000":
            continue
        chave = f"{cpf_it}|{curso_it}"
        mapa_cpf_curso.setdefault(chave, []).append(it)
        mapa_cpf_lista.setdefault(cpf_it, []).append(it)

    ws = imp.conectar_aba_impressos()
    valores = ws.get_all_values()
    if len(valores) <= 1:
        print("⚠️ Aba IMPRESSOS vazia.")
        return

    updates_col_d = []
    sucessos = 0
    nao_encontrados = 0
    falhas = 0
    ja_processados = 0

    for num_linha, row in enumerate(valores[1:], start=2):
        cpf_raw = row[1] if len(row) > 1 else ""
        curso_raw = row[2] if len(row) > 2 else ""
        col_d_atual = row[3].strip() if len(row) > 3 else ""

        cpf = "".join(ch for ch in str(cpf_raw) if ch.isdigit()).zfill(11)
        if not cpf or cpf == "00000000000":
            continue

        if col_d_atual.lower().startswith("cancelado"):
            ja_processados += 1
            continue

        curso_norm = lst.normalizar_texto(curso_raw)
        candidatos = mapa_cpf_curso.get(f"{cpf}|{curso_norm}") or []
        if not candidatos and not curso_norm:
            candidatos = mapa_cpf_lista.get(cpf) or []

        alvo = candidatos.pop(0) if candidatos else None
        if not alvo:
            nao_encontrados += 1
            updates_col_d.append({"range": f"D{num_linha}", "values": [["Não encontrado em Aguardando Pagamento"]]})
            continue

        solic_id = str(alvo.get("_id") or "").strip()
        if args.dry_run:
            sucessos += 1
            updates_col_d.append({"range": f"D{num_linha}", "values": [["[SIMULAÇÃO] Cancelado com sucesso"]]})
            continue

        ok, msg = cancelar_no_lyra(solic_id, headers)
        if ok:
            sucessos += 1
        else:
            falhas += 1
        updates_col_d.append({"range": f"D{num_linha}", "values": [[msg]]})

        # Grava em lotes de 50 na planilha para preservar progresso
        if len(updates_col_d) >= 50:
            ws.batch_update(updates_col_d, value_input_option="USER_ENTERED")
            print(f"📝 Gravado lote de {len(updates_col_d)} status na Coluna D (até linha {num_linha})...")
            updates_col_d.clear()

    if not args.dry_run and updates_col_d:
        ws.batch_update(updates_col_d, value_input_option="USER_ENTERED")

    print("=" * 70)
    print(
        f"✅ Concluído! Cancelados: {sucessos} | Não encontrados: {nao_encontrados} | "
        f"Falhas: {falhas} | Já cancelados antes: {ja_processados}"
    )
    print("=" * 70)


if __name__ == "__main__":
    main()
