"""
=============================================================
  BLING -> SUPABASE — Sincronizador em Tempo Real
  Tokens lidos e atualizados automaticamente do Supabase
=============================================================
"""

import requests
import pandas as pd
import time
from datetime import datetime
from dateutil.relativedelta import relativedelta

# ============================================================
# CONFIGURAÇÃO SUPABASE
# ============================================================

SUPABASE_URL = "https://oxlbbktcbdhgeidkhuhz.supabase.co"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Im94bGJia3RjYmRoZ2VpZGtodWh6Iiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImlhdCI6MTc1NTU1Mjc2OSwiZXhwIjoyMDcxMTI4NzY5fQ.r-0RJReiINQhlnQlEtrtKiMqnM2kkGpYOngBAz-6ge8"

SB_HEADERS = {
    "apikey":        SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type":  "application/json",
    "Prefer":        "resolution=merge-duplicates",
}

INTERVALO_MINUTOS = 5
MESES_RETROATIVOS = 3
BLING_URL = "https://www.bling.com.br/Api/v3"

# ============================================================
# BUSCAR OPERAÇÕES DO SUPABASE (tabela Blings)
# ============================================================

def buscar_operacoes():
    url = f"{SUPABASE_URL}/rest/v1/Blings?select=id,cliente,client_id,client_secret,refresh_token,base64&client_id=neq.&refresh_token=neq."
    r = requests.get(url, headers=SB_HEADERS, timeout=20)
    if r.status_code != 200:
        print(f"  ❌ Erro ao buscar operações do Supabase: {r.status_code}")
        return []
    ops = r.json()
    validas = [op for op in ops if op.get("client_id") and op.get("refresh_token") and op.get("base64")]
    print(f"  📋 {len(validas)} operação(ões) ativa(s): {', '.join(op['cliente'] for op in validas)}")
    return validas

def atualizar_refresh_token(op_id, novo_refresh_token, novo_access_token):
    url = f"{SUPABASE_URL}/rest/v1/Blings?id=eq.{op_id}"
    payload = {"refresh_token": novo_refresh_token, "token": novo_access_token}
    requests.patch(url, headers=SB_HEADERS, json=payload, timeout=20)

# ============================================================
# SUPABASE — SALVAR DADOS
# ============================================================

def supabase_upsert(tabela, registros):
    if not registros: return
    url = f"{SUPABASE_URL}/rest/v1/{tabela}"
    for i in range(0, len(registros), 500):
        lote = registros[i:i+500]
        requests.post(url, headers=SB_HEADERS, json=lote, timeout=30)

# ============================================================
# RENOVAÇÃO DE TOKEN
# ============================================================

def renovar_token(op):
    print(f"  🔄 Renovando token: {op['cliente']}...")
    url = "https://www.bling.com.br/Api/v3/oauth/token"
    headers = {
        "Content-Type":  "application/x-www-form-urlencoded",
        "Authorization": f"Basic {op['base64']}",
    }
    payload = {"grant_type": "refresh_token", "refresh_token": op["refresh_token"]}
    try:
        r = requests.post(url, headers=headers, data=payload, timeout=20)
        r.raise_for_status()
        data = r.json()
        novo_access   = data.get("access_token")
        novo_refresh  = data.get("refresh_token", op["refresh_token"])
        atualizar_refresh_token(op["id"], novo_refresh, novo_access)
        print(f"  ✅ Token renovado: {op['cliente']}")
        return novo_access
    except Exception as e:
        print(f"  ❌ Falha token '{op['cliente']}': Erro na renovação")
        return None

# ============================================================
# BUSCA PAGINADA
# ============================================================

def get_paginado(url, headers, params=None):
    todos, pagina = [], 1
    params = params or {}
    while True:
        params["pagina"] = pagina
        params["limite"] = 100
        try:
            r = requests.get(url, headers=headers, params=params, timeout=30)
            if r.status_code != 200: break
            res = r.json()
        except:
            break
        dados = res.get("data", [])
        if not dados: break
        todos.extend(dados)
        if len(todos) >= res.get("meta", {}).get("total", 0) or len(dados) < 100: break
        pagina += 1
        time.sleep(0.3)
    return todos

# ============================================================
# SINCRONIZAÇÃO DE UMA OPERAÇÃO
# ============================================================

def sincronizar_operacao(op, data_ini, data_fim):
    nome  = op["cliente"]
    token = renovar_token(op)
    if not token: return

    h = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    resumo = {"pedidos": 0, "nfs": 0, "contas": 0}

    # ── Pedidos ──
    print(f"  📦 {nome}: pedidos...")
    dados = get_paginado(f"{BLING_URL}/pedidos/vendas", h, {"dataInicial": data_ini, "dataFinal": data_fim})
    if dados:
        registros = [{
            "id": p.get("id"), "numero": str(p.get("numero","")),
            "data": p.get("data"), "situacao": str(p.get("situacao",{}).get("valor", "")),
            "total_produtos": p.get("totalProdutos", 0),
            "desconto": p.get("desconto",{}).get("valor", 0),
            "valor_total": p.get("total", 0),
            "cliente_nome": p.get("contato",{}).get("nome"),
            "canal_venda": p.get("canalVenda",{}).get("descricao"),
            "operacao": nome, "atualizado_em": datetime.now().isoformat()
        } for p in dados if p.get("id")]
        supabase_upsert("pedidos", registros)
        resumo["pedidos"] = len(registros)

    # ── Notas Fiscais ──
    print(f"  🧾 {nome}: notas fiscais...")
    dados = get_paginado(f"{BLING_URL}/nfe", h, {"dataEmissaoInicial": data_ini, "dataEmissaoFinal": data_fim, "tipo": 1})
    if dados:
        print("\n=== ESTRUTURA DA NFE ===")
        print(dados[0])
        print("========================\n")
        registros = [{
            "id": n.get("id"), "numero": str(n.get("numero","")),
            "serie": str(n.get("serie","")), "data_emissao": n.get("dataEmissao"),
            "situacao": str(n.get("situacao","")),
            "natureza_operacao": str(n.get("naturezaOperacao",{}).get("id", "")),
            "valor_produtos": n.get("valorNota", 0),
            "valor_desconto": 0,
            "valor_total": n.get("valorNota", 0),
            "valor_impostos": 0,
            "cliente_nome": n.get("contato",{}).get("nome"),
            "cliente_cpf_cnpj": n.get("contato",{}).get("numeroDocumento", ""),
            "operacao": nome, "atualizado_em": datetime.now().isoformat()
        } for n in dados if n.get("id")]
        
        supabase_upsert("notas_fiscais", registros)
        resumo["nfs"] = len(registros)

        # Faturamento diário e mensal
        df = pd.DataFrame(registros)
        df["data_emissao"] = pd.to_datetime(df["data_emissao"], errors="coerce")
        df["mes_ano"] = df["data_emissao"].dt.to_period("M").astype(str)

        fat_dia = df.groupby(df["data_emissao"].dt.date).agg(
            nfs=("id","count"), fat_bruto=("valor_produtos","sum"),
            descontos=("valor_desconto","sum"), fat_liquido=("valor_total","sum"),
            impostos=("valor_impostos","sum")).reset_index().rename(columns={"data_emissao":"data"})
        fat_dia["operacao"] = nome
        fat_dia["data"] = fat_dia["data"].astype(str)
        fat_dia["atualizado_em"] = datetime.now().isoformat()
        supabase_upsert("faturamento_diario", fat_dia.to_dict("records"))

        fat_mes = df.groupby("mes_ano").agg(
            nfs=("id","count"), fat_bruto=("valor_produtos","sum"),
            descontos=("valor_desconto","sum"), fat_liquido=("valor_total","sum"),
            impostos=("valor_impostos","sum")).reset_index()
        fat_mes["operacao"] = nome
        fat_mes["atualizado_em"] = datetime.now().isoformat()
        supabase_upsert("faturamento_mensal", fat_mes.to_dict("records"))

    # ── Contas Recebidas ──
    print(f"  💰 {nome}: contas recebidas...")
    dados = get_paginado(f"{BLING_URL}/contas/receber", h, {"dataVencimentoInicial": data_ini, "dataVencimentoFinal": data_fim, "situacaoId": 2})
    if dados:
        registros = [{
            "id": c.get("id"),
            "data_vencimento": c.get("vencimento", ""), 
            "data_recebimento": c.get("vencimento", ""),
            "valor": c.get("valor", 0),
            "valor_recebido": c.get("valor", 0), 
            "descricao": c.get("historico", ""),
            "categoria": str(c.get("categoria",{}).get("id", "")),
            "forma_pagamento": str(c.get("formaPagamento",{}).get("id", "")),
            "contato": c.get("contato",{}).get("nome", ""),
            "operacao": nome, "atualizado_em": datetime.now().isoformat()
        } for c in dados if c.get("id")]
        supabase_upsert("contas_recebidas", registros)
        resumo["contas"] = len(registros)

    print(f"  ✅ {nome}: {resumo['pedidos']} pedidos | {resumo['nfs']} NFs | {resumo['contas']} contas")

# ============================================================
# LOOP PRINCIPAL
# ============================================================

def main():
    ciclo = 1
    while True:
        hoje     = datetime.today()
        data_fim = hoje.strftime("%Y-%m-%d")
        data_ini = (hoje - relativedelta(months=MESES_RETROATIVOS)).replace(day=1).strftime("%Y-%m-%d")

        print(f"\n{'='*60}")
        print(f"  CICLO #{ciclo}  |  {hoje.strftime('%d/%m/%Y %H:%M:%S')}")
        print(f"  Período: {data_ini} → {data_fim}")
        print(f"{'='*60}")

        operacoes = buscar_operacoes()
        if not operacoes:
            time.sleep(60)
            continue

        for op in operacoes:
            print(f"\n🏢 {op['cliente'].upper()}")
            sincronizar_operacao(op, data_ini, data_fim)

        print(f"\n✅ Ciclo #{ciclo} concluído. Próxima atualização em {INTERVALO_MINUTOS} min...")
        ciclo += 1
        time.sleep(INTERVALO_MINUTOS * 60)

if __name__ == "__main__":
    main()