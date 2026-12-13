"""Atualiza e grava os jogos monitorados no JSON compartilhado pelo bot."""

import json
import os
import threading
from tasks.obter_jogos_geral import (
    atualizar_jogos_ao_vivo,
    obter_jogos,
    jogo_tem_time_filtrado,
)

from config import (
    BRAZIL_NATIONAL_TEAM, EUROPEAN_LEAGUES, EUROPEAN_TEAMS,
    SOUTH_AMERICAN_LEAGUES, SOUTH_AMERICAN_TEAMS,
)

_LOCK_ARQUIVO_JOGOS = threading.RLock()


def _gravar_jogos(json_path, jogos):
    diretorio = os.path.dirname(json_path)
    os.makedirs(diretorio, exist_ok=True)
    caminho_temporario = f"{json_path}.tmp"
    with _LOCK_ARQUIVO_JOGOS:
        with open(caminho_temporario, "w", encoding="utf-8") as arquivo:
            json.dump(jogos, arquivo, ensure_ascii=False, indent=4)
        os.replace(caminho_temporario, json_path)


def atualizar_placares_ao_vivo(jogos_existentes):
    """Refreshes and persists live scores independently of league-page scraping."""
    jogos_existentes = jogos_existentes if isinstance(jogos_existentes, list) else []
    jogos_atualizados = atualizar_jogos_ao_vivo(jogos_existentes)
    if jogos_atualizados != jogos_existentes:
        json_path = os.path.join(os.path.dirname(__file__), "..", "data", "dados_jogos.json")
        _gravar_jogos(json_path, jogos_atualizados)
    return jogos_atualizados

# Atualiza a coleta completa para alimentar comandos e alertas automáticos.
def atualizar_arquivo():
    print("🔄 Atualizando dados de jogos com resenha...")
    try:
        # Obtém todos os jogos (brasileiros + europeus)
        todos_jogos = obter_jogos()
        todos_jogos = atualizar_jogos_ao_vivo(todos_jogos)
        
        # Mantém somente jogos dos clubes configurados na região correspondente.
        jogos_brasileiros = []
        jogos_europeus = []
        jogos_selecao = []
        for jogo in todos_jogos:
            liga = str(jogo.get("liga", "")).casefold().strip()
            if liga == "selecao brasileira" and jogo_tem_time_filtrado(
                jogo, [BRAZIL_NATIONAL_TEAM]
            ):
                jogos_selecao.append(jogo)
            elif liga in SOUTH_AMERICAN_LEAGUES and jogo_tem_time_filtrado(
                jogo, SOUTH_AMERICAN_TEAMS
            ):
                jogos_brasileiros.append(jogo)
            elif liga in EUROPEAN_LEAGUES and jogo_tem_time_filtrado(
                jogo, EUROPEAN_TEAMS
            ):
                jogos_europeus.append(jogo)
            elif str(jogo.get("tipo_status", "")).upper() == "AO_VIVO":
                # O feed ao vivo pode descobrir uma partida antes do resumo HTML
                # e, nesse caso, ainda não temos o nome da competição.
                if jogo_tem_time_filtrado(jogo, SOUTH_AMERICAN_TEAMS):
                    jogos_brasileiros.append(jogo)
                elif jogo_tem_time_filtrado(jogo, EUROPEAN_TEAMS):
                    jogos_europeus.append(jogo)

        # Combina ambos: primeiro brasileiros, depois europeus
        jogos_combinados = jogos_brasileiros + jogos_europeus + jogos_selecao

        # Cria o caminho do arquivo de forma compatível
        data_dir = os.path.join(os.path.dirname(__file__), '..', 'data')
        json_path = os.path.join(data_dir, 'dados_jogos.json')

        # Cria o diretório se não existir
        os.makedirs(data_dir, exist_ok=True)

        # Salva também uma lista vazia quando não há jogos, para não manter dados antigos.
        _gravar_jogos(json_path, jogos_combinados)

        # Log detalhado
        print("✅ Arquivo atualizado com sucesso!")
        print(f"   📊 Jogos brasileiros: {len(jogos_brasileiros)}")
        print(f"   📊 Jogos europeus: {len(jogos_europeus)}")
        print(f"   📊 Total de jogos: {len(jogos_combinados)}")
        if not jogos_combinados:
            print("   ℹ️ Nenhum jogo corresponde aos times monitorados nesta coleta.")
    # Registra falhas da coleta com traceback para facilitar o diagnóstico.
    except Exception as e:
        print(f"❌ Erro na task: {e}")
        import traceback
        traceback.print_exc()
