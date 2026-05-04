import requests
from datetime import datetime
import time
import schedule

# ==========================================
# 1. Configurações do Supabase e Bling
# ==========================================
SUPABASE_URL = "https://oxlbbktcbdhgeidkhuhz.supabase.co"
SUPABASE_KEY = "SUA_CHAVE_ANONIMA_AQUI" # Coloque sua chave do Supabase

TOKENS_BLING = {
    "argon": "TOKEN_DE_ACESSO_ARGON",
    "ccc": "TOKEN_DE_ACESSO_CCC",
    "inano": "TOKEN_DE_ACESSO_INANO"
}

# ==========================================
# 2. Função de Extração e Carga (Versão Leve)
# ==========================================
def sincronizar_pedidos_bling(token, nome_operacao):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Buscando dados: {nome_operacao.upper()}...")
    
    # --- Passo A: Puxar do Bling ---
    headers_bling = {'Authorization': f'Bearer {token}'}
    url_bling = 'https://www.bling.com.br/Api/v3/pedidos/vendas'
    params = {'limite': 100} 
    
    try:
        response = requests.get(url_bling, headers=headers_bling, params=params)
        
        if response.status_code == 200:
            pedidos = response.json().get('data', [])
            
            # Monta o pacote de dados
            dados_para_inserir = []
            for pedido in pedidos:
                dados_para_inserir.append({
                    "id_pedido": pedido['id'],
                    "data": pedido['data'], 
                    "faturamento_total": pedido['total'],
                    "operacao": nome_operacao,
                })
            
            # --- Passo B: Enviar para o Supabase (Via API REST direta) ---
            if dados_para_inserir:
                headers_supa = {
                    "apikey": SUPABASE_KEY,
                    "Authorization": f"Bearer {SUPABASE_KEY}",
                    "Content-Type": "application/json",
                    "Prefer": "resolution=merge-duplicates" # Faz o Upsert não duplicar dados
                }
                # Substitua "id_pedido" abaixo pelo nome exato da coluna que é a Chave Primária na sua tabela
                url_supa = f"{SUPABASE_URL}/rest/v1/pedidos?on_conflict=id_pedido"
                
                res_supa = requests.post(url_supa, headers=headers_supa, json=dados_para_inserir)
                
                if res_supa.status_code in [200, 201]:
                    print(f"✅ {len(pedidos)} pedidos de {nome_operacao.upper()} sincronizados!")
                else:
                    print(f"❌ Erro ao salvar no banco: {res_supa.text}")
                    
        else:
            print(f"❌ Erro no Bling da {nome_operacao.upper()}: {response.status_code}")
            
    except Exception as e:
        print(f"⚠️ Erro de conexão com {nome_operacao.upper()}: {e}")

# ==========================================
# 3. Rotina de Atualização
# ==========================================
def rotina_principal():
    print(f"\n--- Iniciando nova varredura ({datetime.now().strftime('%d/%m/%Y %H:%M:%S')}) ---")
    for operacao, token in TOKENS_BLING.items():
        sincronizar_pedidos_bling(token, operacao)
    print("--- Varredura concluída. Aguardando próximo ciclo... ---\n")

# ==========================================
# 4. Loop Infinito
# ==========================================
if __name__ == "__main__":
    schedule.every(15).minutes.do(rotina_principal)
    rotina_principal() # Roda a primeira vez na hora
    
    while True:
        schedule.run_pending()
        time.sleep(1)