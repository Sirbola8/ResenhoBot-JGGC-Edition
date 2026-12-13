# Ponto de entrada do ResenhoBot: reúne integrações, comandos e monitoramento automático de partidas.
import discord
from discord.ext import commands, tasks
import os
import re
import unicodedata

from dotenv import load_dotenv

load_dotenv()

from config import (
    BRAZIL_NATIONAL_TEAM,
    BRAZILIAN_TEAMS,
    CHECK_INTERVAL,
    EUROPEAN_TEAMS,
    TEAM_ALIASES,
)
from tasks.task_update_data import atualizar_arquivo, atualizar_placares_ao_vivo
from tasks.obter_jogos_geral import (
    jogo_tem_time_filtrado,
    obter_classificacao_fase_grupos,
)
from functions.team_utils import time_corresponde
from functions.task_monitor_resenha import verificar_resenha
from functions.task_european_ucl import obter_proximo_jogo_european_teams
from functions.task_brazilian import obter_proximo_jogo_brasileirao
from functions.task_match_info import (
    obter_detalhes_dos_jogos,
    adicionar_campos_local_arbitragem,
    limpar_cache_consultas,
)
from functions.league_standings import (
    LIGAS_CLASSIFICACAO,
    localizar_liga,
    obter_classificacao_liga,
)
import json
import asyncio
import datetime
from zoneinfo import ZoneInfo
from config import EUROPEAN_LEAGUES, SOUTH_AMERICAN_LEAGUES

# ============================================================
# CONFIGURAÇÕES
# ============================================================
# Token usado para autenticar o bot no Discord.
DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "")
 

# INTENTS E CLIENTE: habilita a leitura do conteúdo para reconhecer comandos iniciados por !.
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='!', intents=intents, case_insensitive=True)
# Os comandos consultam este JSON; o fuso define qual data conta como "hoje" para os jogos.
DATA_PATH = os.path.join(os.path.dirname(__file__), 'data', 'dados_jogos.json')
GUILD_SETTINGS_PATH = os.path.join(
    os.path.dirname(__file__), 'data', 'monitoramento_servidores.json'
)
FUSO_BRASIL = ZoneInfo('America/Sao_Paulo')
_aviso_selecao_verificado_nesta_execucao = False
_INTERVALO_ATUALIZACAO_COMPLETA = 5 * 60
_INTERVALO_ATUALIZACAO_DETALHES = 60
_ultima_atualizacao_completa = 0.0
_ultima_atualizacao_detalhes = 0.0
_tarefa_atualizacao_completa = None
_tarefa_atualizacao_detalhes = None
AVISO_SELECAO_BRASILEIRA = (
    'data fifa ta chegando cambada de chupa engole, preparem-se pra sofrer '
    'com a seleção bostileira mais uma vez kkkkk:shit::flag_br:'
)


def _carregar_configuracoes_servidores():
    try:
        with open(GUILD_SETTINGS_PATH, 'r', encoding='utf-8') as arquivo:
            dados = json.load(arquivo)
        return dados if isinstance(dados, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _salvar_configuracoes_servidores():
    temporario = f'{GUILD_SETTINGS_PATH}.tmp'
    with open(temporario, 'w', encoding='utf-8') as arquivo:
        json.dump(guild_settings, arquivo, ensure_ascii=False, indent=2)
    os.replace(temporario, GUILD_SETTINGS_PATH)


guild_settings = _carregar_configuracoes_servidores()
_setup_lock = asyncio.Lock()
_automatic_notifications_lock = asyncio.Lock()
_prompted_guilds = set()
_pending_team_confirmations = set()
BRAZILIAN_TEAM_SET = set(BRAZILIAN_TEAMS)
# Catálogo completo usado nas consultas manuais que não dependem do filtro de cada servidor.
ELIGIBLE_TEAMS = BRAZILIAN_TEAMS + EUROPEAN_TEAMS


def _normalizar_entrada(texto):
    texto = unicodedata.normalize('NFKD', str(texto or '').casefold())
    sem_acentos = ''.join(
        caractere for caractere in texto
        if not unicodedata.combining(caractere)
    )
    return ' '.join(re.findall(r'[a-z0-9]+', sem_acentos))


def _mapa_aliases_times():
    mapa = {}
    for time in ELIGIBLE_TEAMS:
        for alias in TEAM_ALIASES.get(time, (time,)):
            mapa.setdefault(_normalizar_entrada(alias), time)
        mapa.setdefault(_normalizar_entrada(time), time)
    return mapa


TEAM_BY_ALIAS = _mapa_aliases_times()

TEAM_COUNTRY_FLAGS = {
    **{time: '🇧🇷' for time in BRAZILIAN_TEAMS},
    'AC Milan': '🇮🇹',
    'Inter Milan': '🇮🇹',
    'Juventus': '🇮🇹',
    'Paris Saint-Germain': '🇫🇷',
    'Bayern Munich': '🇩🇪',
    'Borussia Dortmund': '🇩🇪',
    'Atletico Madrid': '🇪🇸',
    'Barcelona': '🇪🇸',
    'Real Madrid': '🇪🇸',
    'Chelsea': '🇬🇧',
    'Manchester United': '🇬🇧',
    'Manchester City': '🇬🇧',
    'Tottenham': '🇬🇧',
    'Liverpool': '🇬🇧',
    'Arsenal': '🇬🇧',
    'River Plate': '🇦🇷',
    'Boca Juniors': '🇦🇷',
    'Estudiantes': '🇦🇷',
    'Lanús': '🇦🇷',
    'Rosario Central': '🇦🇷',
    'Racing Club': '🇦🇷',
    'Vélez Sarsfield': '🇦🇷',
    'Peñarol': '🇺🇾',
    'Nacional': '🇺🇾',
    'Coquimbo Unido': '🇨🇱',
    'Colo-Colo': '🇨🇱',
    'Libertad': '🇵🇾',
    'Cerro Porteño': '🇵🇾',
    'LDU Quito': '🇪🇨',
    'Independiente del Valle': '🇪🇨',
    'Barcelona SC': '🇪🇨',
    'Ind. Medellín': '🇨🇴',
    'Atlético Nacional': '🇨🇴',
    'Millonarios': '🇨🇴',
    'Tolima': '🇨🇴',
    'Universitario': '🇵🇪',
    'Alianza Lima': '🇵🇪',
    'Always Ready': '🇧🇴',
    'Bolívar': '🇧🇴',
    'Carabobo': '🇻🇪',
    'Universidad Central': '🇻🇪',
    'Argentina': '🇦🇷',
    'Brasil': '🇧🇷',
    'Bolívia': '🇧🇴',
    'Chile': '🇨🇱',
    'Colômbia': '🇨🇴',
    'Equador': '🇪🇨',
    'Paraguai': '🇵🇾',
    'Peru': '🇵🇪',
    'Uruguai': '🇺🇾',
    'Venezuela': '🇻🇪',
    'México': '🇲🇽',
    'Estados Unidos': '🇺🇸',
    'EUA': '🇺🇸',
    'Canadá': '🇨🇦',
    'Japão': '🇯🇵',
    'Coreia do Sul': '🇰🇷',
    'Austrália': '🇦🇺',
    'Irã': '🇮🇷',
    'Arábia Saudita': '🇸🇦',
    'Catar': '🇶🇦',
    'Uzbequistão': '🇺🇿',
    'Jordânia': '🇯🇴',
    'Espanha': '🇪🇸',
    'França': '🇫🇷',
    'Alemanha': '🇩🇪',
    'Portugal': '🇵🇹',
    'Países Baixos': '🇳🇱',
    'Bélgica': '🇧🇪',
    'Croácia': '🇭🇷',
    'Suíça': '🇨🇭',
    'Áustria': '🇦🇹',
    'Noruega': '🇳🇴',
    'Inglaterra': '🇬🇧',
    'Reino Unido': '🇬🇧',
    'Escócia': '🇬🇧',
    'Irlanda': '🇮🇪',
    'Suécia': '🇸🇪',
    'Dinamarca': '🇩🇰',
    'Polônia': '🇵🇱',
    'Sérvia': '🇷🇸',
    'Eslovênia': '🇸🇮',
    'Eslováquia': '🇸🇰',
    'Grécia': '🇬🇷',
    'Turquia': '🇹🇷',
    'Hungria': '🇭🇺',
    'Romênia': '🇷🇴',
    'República Tcheca': '🇨🇿',
    'Bósnia e Herzegovina': '🇧🇦',
    'Holanda': '🇳🇱',
    'Marrocos': '🇲🇦',
    'Senegal': '🇸🇳',
    'Costa do Marfim': '🇨🇮',
    'Egito': '🇪🇬',
    'África do Sul': '🇿🇦',
    'Curaçao': '🇨🇼',
    'Haiti': '🇭🇹',
    'Tunísia': '🇹🇳',
    'Nova Zelândia': '🇳🇿',
    'Cabo Verde': '🇨🇻',
    'Gana': '🇬🇭',
    'Iraque': '🇮🇶',
    'Panamá': '🇵🇦',
    'R. D. Congo': '🇨🇩',
    'Congo DR': '🇨🇩',
    'República Democrática do Congo': '🇨🇩',
    'Cusco': '🇵🇪',
    'Ind. Rivadavia': '🇦🇷',
    'La Guaira': '🇻🇪',
    'Universidad Católica': '🇪🇨',
    'Platense': '🇦🇷',
    'Santa Fe': '🇨🇴',
    'Ind. del Valle': '🇪🇨',
    'Macara': '🇪🇨',
    'Tigre': '🇦🇷',
    'América de Cali': '🇨🇴',
    'Alianza Atl.': '🇵🇪',
    'Cienciano': '🇵🇪',
    'Juventud': '🇺🇾',
    'Puerto Cabello': '🇻🇪',
    "O'Higgins": '🇨🇱',
    'Boston River': '🇺🇾',
    'Recoleta': '🇵🇾',
    'San Lorenzo': '🇦🇷',
    'Dep. Cuenca': '🇪🇨',
    'Caracas': '🇻🇪',
    'Independiente': '🇦🇷',
    'Montevideo City': '🇺🇾',
    'Dep. Riestra': '🇦🇷',
    'Palestino': '🇨🇱',
    'Olimpia Asuncion': '🇵🇾',
    'Audax Italiano': '🇨🇱',
    'Barracas Central': '🇦🇷',
    'Blooming': '🇧🇴',
    'Red Bull Bragantino': '🇧🇷',
}
COUNTRY_FLAGS_BY_LEAGUE = {
    'brasileirao serie a': '🇧🇷',
    'italia': '🇮🇹',
    'inglaterra': '🇬🇧',
    'franca': '🇫🇷',
    'alemanha': '🇩🇪',
    'espanha': '🇪🇸',
}
COUNTRY_FLAGS_BY_CODE = {
    'bra': '🇧🇷', 'arg': '🇦🇷', 'uru': '🇺🇾', 'chi': '🇨🇱',
    'par': '🇵🇾', 'ecu': '🇪🇨', 'col': '🇨🇴', 'per': '🇵🇪',
    'bol': '🇧🇴', 'ven': '🇻🇪', 'mex': '🇲🇽', 'usa': '🇺🇸',
    'can': '🇨🇦', 'jpn': '🇯🇵', 'kor': '🇰🇷', 'aus': '🇦🇺',
    'irn': '🇮🇷', 'ksa': '🇸🇦', 'qat': '🇶🇦', 'uzb': '🇺🇿',
    'jor': '🇯🇴', 'esp': '🇪🇸', 'fra': '🇫🇷', 'ger': '🇩🇪',
    'por': '🇵🇹', 'ned': '🇳🇱', 'bel': '🇧🇪', 'cro': '🇭🇷',
    'sui': '🇨🇭', 'aut': '🇦🇹', 'nor': '🇳🇴', 'eng': '🇬🇧',
    'sco': '🇬🇧', 'irl': '🇮🇪', 'swe': '🇸🇪', 'den': '🇩🇰',
    'pol': '🇵🇱', 'srb': '🇷🇸', 'slo': '🇸🇮', 'svk': '🇸🇰',
    'gre': '🇬🇷', 'tur': '🇹🇷', 'hun': '🇭🇺', 'rou': '🇷🇴',
    'cze': '🇨🇿', 'bih': '🇧🇦', 'mar': '🇲🇦', 'sen': '🇸🇳',
    'civ': '🇨🇮', 'egy': '🇪🇬', 'rsa': '🇿🇦', 'gha': '🇬🇭',
    'alg': '🇩🇿', 'nz': '🇳🇿', 'nzl': '🇳🇿', 'cpv': '🇨🇻',
    'hai': '🇭🇹', 'tun': '🇹🇳', 'irq': '🇮🇶', 'pan': '🇵🇦',
    'cu': '🇨🇼', 'cod': '🇨🇩', 'con': '🇨🇩',
}
TEAM_COUNTRY_FLAGS_NORMALIZED = {
    _normalizar_entrada(time): bandeira
    for time, bandeira in TEAM_COUNTRY_FLAGS.items()
}
CONTINENTAL_CLUB_FLAGS = {
    'Barcelona': '🇪🇨',
}
CONTINENTAL_CLUB_FLAGS_NORMALIZED = {
    _normalizar_entrada(time): bandeira
    for time, bandeira in CONTINENTAL_CLUB_FLAGS.items()
}

GROUP_STAGE_ALIASES = {
    'libertadores': ('libertadores', 'copa libertadores', 'liberta'),
    'sulamericana': (
        'sulamericana', 'sul-americana', 'sul americana',
        'copa sulamericana', 'copa sul-americana', 'copa sul americana',
        'sudamericana', 'sula',
    ),
    'copa do mundo': (
        'copa do mundo', 'copadomundo', 'mundo', 'mundial', 'world cup',
        'campeonato do mundo',
    ),
}
GROUP_STAGE_BY_COMPACT_ALIAS = {
    re.sub(r'[^a-z0-9]', '', _normalizar_entrada(alias)): torneio
    for torneio, aliases in GROUP_STAGE_ALIASES.items()
    for alias in aliases
}


def _bandeira_do_time(nome, liga=None):
    # O feed de partidas inclui o país entre parênteses ("Flamengo (Bra)").
    texto = str(nome or '').strip()
    sufixo_pais = re.search(r'\s*\(([^()]*)\)\s*$', texto)
    bandeira_sufixo = ''
    if sufixo_pais:
        bandeira_sufixo = COUNTRY_FLAGS_BY_CODE.get(
            _normalizar_entrada(sufixo_pais.group(1)), ''
        )
        texto = texto[:sufixo_pais.start()].strip()

    nome = texto
    normalizado = _normalizar_entrada(nome)
    liga_normalizada = str(liga or '').casefold().strip()
    if liga_normalizada in {'libertadores', 'sulamericana'}:
        bandeira_competicao = CONTINENTAL_CLUB_FLAGS_NORMALIZED.get(normalizado)
        if bandeira_competicao:
            return bandeira_competicao
    for time, bandeira in TEAM_COUNTRY_FLAGS.items():
        if time_corresponde(nome, time):
            return bandeira
    bandeira = TEAM_COUNTRY_FLAGS_NORMALIZED.get(normalizado, '')
    if bandeira:
        return bandeira
    return bandeira_sufixo or COUNTRY_FLAGS_BY_LEAGUE.get(
        liga_normalizada, ''
    )


def _nome_com_bandeira(nome, liga=None):
    bandeira = _bandeira_do_time(nome, liga)
    return f'{bandeira} {nome}' if bandeira else str(nome)


def _compactar_comando(texto):
    return re.sub(r'[^a-z0-9]', '', _normalizar_entrada(texto))


def _extrair_comando_fase_grupos(conteudo):
    if not str(conteudo or '').strip().startswith('!'):
        return None
    comando = _compactar_comando(str(conteudo).strip()[1:])
    for prefixo in ('fasegrupos', 'fg'):
        if comando.startswith(prefixo):
            torneio = GROUP_STAGE_BY_COMPACT_ALIAS.get(comando[len(prefixo):])
            return torneio or ''
    return None


def _resolver_comando_jogos_time(conteudo):
    # Resolve !jogos<apelido> antes do parser do discord.py, aceitando nomes com espaços e acentos.
    if not str(conteudo or '').strip().startswith('!'):
        return None
    comando = _compactar_comando(str(conteudo).strip()[1:])
    if not comando.startswith('jogos'):
        return None
    apelido = comando[len('jogos'):]
    if not apelido:
        return None
    for time in ELIGIBLE_TEAMS:
        aliases = TEAM_ALIASES.get(time, (time,))
        if any(_compactar_comando(alias) == apelido for alias in aliases + (time,)):
            return time
    return None


def _resolver_time(texto):
    return TEAM_BY_ALIAS.get(_normalizar_entrada(texto))


def _times_do_servidor(guild_id, regiao=None):
    configuracao = guild_settings.get(str(guild_id), {})
    times = configuracao.get('teams', [])
    if regiao == 'brasil':
        return [time for time in times if time in BRAZILIAN_TEAM_SET]
    if regiao == 'europa':
        return [time for time in times if time in EUROPEAN_TEAMS]
    return list(times)


# ALERTAS AO VIVO: comparam cada coleta por servidor/canal e guardam o estado
# no JSON para detectar mudanças uma única vez, mesmo após reinícios do bot.
def _canais_configurados(configuracao):
    """Aceita tanto um canal quanto a lista de canais salva nas configurações."""
    ids = configuracao.get('channel_id') or []
    if not isinstance(ids, (list, tuple, set)):
        ids = [ids]
    canais = []
    for canal_id in ids:
        try:
            canal_id = int(canal_id)
        except (TypeError, ValueError):
            continue
        if canal_id and canal_id not in canais:
            canais.append(canal_id)
    return canais


def _inicio_jogo(jogo):
    try:
        inicio = datetime.datetime.strptime(
            f"{jogo.get('data', '')} {str(jogo.get('hora', ''))[:5]}",
            '%Y-%m-%d %H:%M',
        )
    except (TypeError, ValueError):
        return None
    return FUSO_BRASIL.localize(inicio)


def _chave_partida_agendada(jogo):
    campos = (
        jogo.get('id', ''), jogo.get('liga', ''), jogo.get('data', ''),
        jogo.get('hora', ''), jogo.get('mandante', ''), jogo.get('visitante', ''),
    )
    return '|'.join(_normalizar_entrada(campo) for campo in campos)


# Nas competições de mata-mata, o feed não identifica a perna; a volta é inferida
# pelo confronto invertido recente, e a prorrogação só é considerada nas copas elegíveis.
LIGAS_COM_JOGOS_DE_VOLTA = {
    'libertadores', 'champions league', 'europa league', 'conference league',
}
LIGAS_COM_PRORROGACAO = {
    'champions league', 'europa league', 'conference league',
}


def _placar_em_gols(placar):
    partes = re.fullmatch(r'\s*(\d+)\s*x\s*(\d+)\s*', str(placar or ''), re.I)
    if not partes:
        return None
    return int(partes.group(1)), int(partes.group(2))


def _chave_partida_ao_vivo(jogo):
    identificador = str(jogo.get('id', '')).strip()
    if identificador:
        return identificador
    return _chave_partida_agendada(jogo)


def _nomes_de_times_correspondem(nome_a, nome_b):
    time_a = _resolver_time(nome_a)
    time_b = _resolver_time(nome_b)
    if time_a and time_b:
        return time_a == time_b
    return (
        _normalizar_entrada(nome_a) == _normalizar_entrada(nome_b)
        or time_corresponde(nome_a, nome_b)
        or time_corresponde(nome_b, nome_a)
    )


def _time_esta_no_filtro(nome, times):
    canonico = _resolver_time(nome)
    return any(
        _nomes_de_times_correspondem(nome, _resolver_time(time) or time)
        or (canonico is not None and canonico == _resolver_time(time))
        for time in times
    )


def _agregado_jogo_de_volta(jogo, jogos, placar_atual=None, historico=None):
    """Detecta a volta pelo duelo invertido encerrado de 3 a 14 dias antes e soma os gols da ida ao placar atual."""
    liga = _normalizar_entrada(jogo.get('liga', ''))
    if liga not in LIGAS_COM_JOGOS_DE_VOLTA:
        return None

    inicio_atual = _inicio_jogo(jogo)
    if inicio_atual is None:
        return None

    partidas_anteriores = list(jogos)
    if historico:
        partidas_anteriores.extend(historico)
    id_atual = str(jogo.get('id', '')).strip()
    for anterior in partidas_anteriores:
        if anterior is jogo or not isinstance(anterior, dict):
            continue
        if id_atual and str(anterior.get('id', '')).strip() == id_atual:
            continue
        if _normalizar_entrada(anterior.get('liga', '')) != liga:
            continue
        if str(anterior.get('tipo_status', '')).upper() != 'ENCERRADO':
            continue
        if not (
            _nomes_de_times_correspondem(
                jogo.get('mandante', ''), anterior.get('visitante', '')
            )
            and _nomes_de_times_correspondem(
                jogo.get('visitante', ''), anterior.get('mandante', '')
            )
        ):
            continue

        inicio_anterior = _inicio_jogo(anterior)
        if inicio_anterior is None:
            continue
        intervalo = inicio_atual - inicio_anterior
        if not datetime.timedelta(days=3) <= intervalo <= datetime.timedelta(days=14):
            continue

        gols_anteriores = _placar_em_gols(anterior.get('placar'))
        if gols_anteriores is None:
            continue
        gols_atuais = _placar_em_gols(
            jogo.get('placar') if placar_atual is None else placar_atual
        ) or (0, 0)
        # A partida atual tem os mandos invertidos em relação à ida.
        agregado_mandante = gols_anteriores[1] + gols_atuais[0]
        agregado_visitante = gols_anteriores[0] + gols_atuais[1]
        return agregado_mandante, agregado_visitante
    return None


def _fases_partida_ao_vivo(
    jogo, estado, pode_prorrogar, agregado_empatado=False
):
    """Traduz o relógio/status em marcos inéditos, recuperando etapas omitidas entre duas coletas."""
    tempo = str(jogo.get('tempo_partida', '')).strip()
    tempo_normalizado = _normalizar_entrada(tempo)
    sent = set(estado.get('avisos', []))
    fases = []

    def adicionar(chave):
        if chave not in sent and chave not in fases:
            fases.append(chave)

    eh_intervalo = (
        tempo_normalizado in {'ht', 'half time', 'halftime', 'intervalo'}
        or 'half time' in tempo_normalizado
        or 'intervalo' in tempo_normalizado
    )
    segundo_tempo = any(
        marcador in tempo_normalizado
        for marcador in ('2nd half', 'second half', '2o tempo', '2 tempo')
    )
    minuto = None
    encontrado = re.search(r'(?<!\d)(\d{1,3})(?:\s*\+\s*\d+)?\s*[\'’]?', tempo)
    if encontrado:
        try:
            minuto = int(encontrado.group(1))
        except ValueError:
            pass

    if eh_intervalo:
        adicionar('fim_primeiro_tempo')
    elif segundo_tempo or (minuto is not None and 46 <= minuto <= 90):
        adicionar('fim_primeiro_tempo')
        adicionar('inicio_segundo_tempo')

    if pode_prorrogar:
        tem_indicador_prorrogacao = (
            'extra time' in tempo_normalizado
            or 'overtime' in tempo_normalizado
            or 'prorrogacao' in tempo_normalizado
            or tempo_normalizado == 'et'
            or tempo_normalizado.startswith('et ')
            or (agregado_empatado and minuto is not None and minuto >= 91)
        )
        segundo_periodo_extra = any(
            marcador in tempo_normalizado
            for marcador in ('2nd extra', 'second extra', 'extra time 2', 'et 2')
        )
        primeiro_periodo_extra_iniciado = (
            'inicio_primeiro_tempo_prorrogacao' in sent
        )
        if tem_indicador_prorrogacao:
            if segundo_periodo_extra or (minuto is not None and minuto >= 106):
                adicionar('inicio_primeiro_tempo_prorrogacao')
                adicionar('fim_primeiro_tempo_prorrogacao')
                adicionar('inicio_segundo_tempo_prorrogacao')
            elif minuto is not None and minuto >= 105:
                adicionar('inicio_primeiro_tempo_prorrogacao')
                adicionar('fim_primeiro_tempo_prorrogacao')
                adicionar('inicio_segundo_tempo_prorrogacao')
            elif any(
                marcador in tempo_normalizado
                for marcador in ('break', 'intervalo')
            ):
                adicionar('inicio_primeiro_tempo_prorrogacao')
                adicionar('fim_primeiro_tempo_prorrogacao')
            else:
                adicionar('inicio_primeiro_tempo_prorrogacao')
        elif primeiro_periodo_extra_iniciado and minuto is not None and minuto >= 105:
            adicionar('fim_primeiro_tempo_prorrogacao')
            adicionar('inicio_segundo_tempo_prorrogacao')

        # O feed pode passar diretamente do segundo tempo da prorrogação ao encerrado.
        if (
            str(jogo.get('tipo_status', '')).upper() == 'ENCERRADO'
            and 'inicio_segundo_tempo_prorrogacao' in sent
        ):
            adicionar('fim_segundo_tempo_prorrogacao')
    return fases


def _texto_alerta_partida_ao_vivo(
    tipo, jogo, placar, agregado=None, times_monitorados=None
):
    # Gols de times filtrados recebem provocação de comemoração; gols sofridos, de cobrança.
    mandante = discord.utils.escape_markdown(str(jogo.get('mandante', '?')))
    visitante = discord.utils.escape_markdown(str(jogo.get('visitante', '?')))
    competencia = discord.utils.escape_markdown(str(jogo.get('liga', 'Partida')))
    partida = f'**{mandante} x {visitante}**'
    placar_atual = f'**{mandante} {placar} {visitante}**'
    if tipo == 'inicio_partida':
        placar_inicial = f'**{mandante} 0 x 0 {visitante}**'
        resumo_agregado = (
            f' (agregado {agregado[0]} x {agregado[1]})' if agregado else ''
        )
        return (
            f'🔴 A bola rolou em {partida}: {placar_inicial}{resumo_agregado}. '
            f'Já pode preparar a corneta. · {competencia}'
        )
    if tipo == 'gol_mandante':
        time_gol = mandante
        time_monitorado = _time_esta_no_filtro(
            jogo.get('mandante', ''), times_monitorados or []
        )
    elif tipo == 'gol_visitante':
        time_gol = visitante
        time_monitorado = _time_esta_no_filtro(
            jogo.get('visitante', ''), times_monitorados or []
        )
    else:
        time_gol = ''
        time_monitorado = False
    if tipo in {'gol_mandante', 'gol_visitante'}:
        if time_monitorado:
            zoeira = f'🔥 {time_gol} guardou! O rival já está procurando desculpa no VAR.'
        else:
            zoeira = f'💀 Gol de {time_gol}. O time do radar tomou e agora vai ter que correr atrás.'
        return f'{zoeira}\n⚽ {placar_atual} · {competencia}'

    mensagens = {
        'fim_primeiro_tempo': '⏸️ Fim do primeiro tempo. Intervalo pra hidratar e ensaiar a desculpa.',
        'inicio_segundo_tempo': '▶️ Começou o segundo tempo. Voltaram do intervalo com alguma ideia?',
        'inicio_primeiro_tempo_prorrogacao': '⏱️ Começou o primeiro tempo da prorrogação. O sofrimento ganhou hora extra.',
        'fim_primeiro_tempo_prorrogacao': '⏸️ Fim do primeiro tempo da prorrogação. Ainda tem mais novela vindo aí.',
        'inicio_segundo_tempo_prorrogacao': '▶️ Começou o segundo tempo da prorrogação. Aguenta o coração, fiscal de sofá.',
        'fim_segundo_tempo_prorrogacao': '🏁 Fim do segundo tempo da prorrogação. Acabou a gasolina; agora é sobreviver ao resultado.',
    }
    return f'{mensagens[tipo]}\n⚽ {placar_atual} · {competencia}'


async def _monitorar_partidas_ao_vivo(jogos):
    """Compara placar e fase por servidor/canal, envia só transições e persiste os avisos para evitar duplicatas."""
    jogos_por_chave = {
        _chave_partida_ao_vivo(jogo): jogo
        for jogo in jogos if isinstance(jogo, dict)
    }
    agora = datetime.datetime.now(FUSO_BRASIL)

    for guild in bot.guilds:
        configuracao = guild_settings.get(str(guild.id), {})
        if not configuracao.get('initialized'):
            continue
        times = configuracao.get('teams') or []
        canais = _canais_configurados(configuracao)
        if not times or not canais:
            continue

        for canal_id in canais:
            canal = bot.get_channel(canal_id)
            if canal is None:
                try:
                    canal = await bot.fetch_channel(canal_id)
                except discord.HTTPException as error:
                    print(f'[AO VIVO] Canal {canal_id} indisponível: {error}')
                    continue

            estados_por_canal = configuracao.setdefault('live_match_states', {})
            estado_canal = estados_por_canal.setdefault(str(canal_id), {})
            chaves_vistas = set()

            for chave, jogo in jogos_por_chave.items():
                status = str(jogo.get('tipo_status', '')).upper()
                estado = estado_canal.get(chave)
                monitorado = any(
                    _time_esta_no_filtro(jogo.get(lado, ''), times)
                    for lado in ('mandante', 'visitante')
                )
                if not monitorado or (status != 'AO_VIVO' and not estado):
                    continue
                chaves_vistas.add(chave)

                estado = estado or {'placar': '0 x 0', 'avisos': []}
                estado.setdefault('placar', '0 x 0')
                estado.setdefault('avisos', [])
                estado_canal[chave] = estado
                estado.update({
                    'id': str(jogo.get('id', '')).strip(),
                    'liga': str(jogo.get('liga', '')).strip(),
                    'mandante': str(jogo.get('mandante', '')).strip(),
                    'visitante': str(jogo.get('visitante', '')).strip(),
                    'data': str(jogo.get('data', '')).strip(),
                    'hora': str(jogo.get('hora', '')).strip(),
                    'tipo_status': status,
                })
                placar = str(jogo.get('placar', '0 x 0')).strip()
                gols_atuais = _placar_em_gols(placar) or (0, 0)
                gols_anteriores = _placar_em_gols(estado.get('placar')) or (0, 0)
                historico_canal = list(estado_canal.values())
                agregado = _agregado_jogo_de_volta(
                    jogo, jogos, historico=historico_canal
                )
                agregado_inicial = _agregado_jogo_de_volta(
                    jogo, jogos, placar_atual='0 x 0',
                    historico=historico_canal,
                )
                liga = _normalizar_entrada(jogo.get('liga', ''))
                pode_prorrogar = agregado is not None and liga in LIGAS_COM_PRORROGACAO

                eventos = []
                avisos = set(estado.get('avisos', []))
                if status == 'AO_VIVO' and 'inicio_partida' not in avisos:
                    eventos.append(('inicio_partida', 'inicio_partida'))

                if gols_atuais[0] > gols_anteriores[0]:
                    eventos.append((
                        'gol_mandante', f'gol_mandante_{gols_atuais[0]}'
                    ))
                if gols_atuais[1] > gols_anteriores[1]:
                    eventos.append((
                        'gol_visitante', f'gol_visitante_{gols_atuais[1]}'
                    ))

                agregado_empatado = (
                    agregado is not None and agregado[0] == agregado[1]
                )
                for fase in _fases_partida_ao_vivo(
                    jogo, estado, pode_prorrogar,
                    agregado_empatado=agregado_empatado,
                ):
                    eventos.append((fase, fase))

                for tipo, token in eventos:
                    if token in estado['avisos']:
                        continue
                    mensagem = _texto_alerta_partida_ao_vivo(
                        tipo, jogo, placar,
                        agregado_inicial if tipo == 'inicio_partida' else agregado,
                        times_monitorados=times,
                    )
                    try:
                        await canal.send(
                            mensagem,
                            allowed_mentions=discord.AllowedMentions.none(),
                        )
                    except discord.HTTPException as error:
                        print(f'[AO VIVO] Falha ao enviar aviso em {canal_id}: {error}')
                        continue

                    estado['avisos'].append(token)
                    if tipo == 'gol_mandante':
                        gols_anteriores = (gols_atuais[0], gols_anteriores[1])
                    elif tipo == 'gol_visitante':
                        gols_anteriores = (gols_anteriores[0], gols_atuais[1])
                    estado['placar'] = f'{gols_anteriores[0]} x {gols_anteriores[1]}'
                    estado['atualizado_em'] = agora.isoformat()
                    try:
                        _salvar_configuracoes_servidores()
                    except OSError as error:
                        print(f'[AO VIVO] Falha ao salvar estado da partida: {error}')

                if gols_atuais[0] < gols_anteriores[0]:
                    gols_anteriores = (gols_atuais[0], gols_anteriores[1])
                if gols_atuais[1] < gols_anteriores[1]:
                    gols_anteriores = (gols_anteriores[0], gols_atuais[1])
                estado['placar'] = f'{gols_anteriores[0]} x {gols_anteriores[1]}'
                estado['atualizado_em'] = agora.isoformat()
                estado_canal[chave] = estado

            # Remove estados antigos para manter pequeno o arquivo de configurações.
            for chave, estado in list(estado_canal.items()):
                if chave in chaves_vistas:
                    continue
                try:
                    atualizado_em = datetime.datetime.fromisoformat(
                        estado.get('atualizado_em', '')
                    )
                    if atualizado_em.tzinfo is None:
                        atualizado_em = FUSO_BRASIL.localize(atualizado_em)
                except (TypeError, ValueError):
                    atualizado_em = agora - datetime.timedelta(days=4)
                if agora - atualizado_em > datetime.timedelta(days=14):
                    estado_canal.pop(chave, None)

    try:
        _salvar_configuracoes_servidores()
    except OSError as error:
        print(f'[AO VIVO] Falha ao salvar estados das partidas: {error}')


def _avisos_agendados_devidos(jogo, agora, janela):
    """Seleciona lembretes de 24 h e 30 min dentro da janela do ciclo de agenda."""
    if str(jogo.get('tipo_status', '')).upper() == 'ENCERRADO':
        return []

    inicio = _inicio_jogo(jogo)
    if inicio is None:
        return []

    avisos = []
    status = str(jogo.get('tipo_status', '')).upper()
    if inicio > agora and status != 'AO_VIVO':
        for nome, antecedencia in (
            ('24h', datetime.timedelta(hours=24)),
            ('30m', datetime.timedelta(minutes=30)),
        ):
            horario_aviso = inicio - antecedencia
            if horario_aviso <= agora < horario_aviso + janela:
                avisos.append(nome)

    horario_diario = agora.replace(hour=13, minute=0, second=0, microsecond=0)
    if (
        inicio.date() == agora.date()
        and horario_diario <= agora < horario_diario + janela
    ):
        avisos.append('13h')
    return avisos


def _mensagem_aviso_agendado(jogo, avisos):
    mandante = discord.utils.escape_markdown(str(jogo.get('mandante', '?')))
    visitante = discord.utils.escape_markdown(str(jogo.get('visitante', '?')))
    partida = f'**{mandante} x {visitante}**'
    linhas = []
    if '24h' in avisos:
        linhas.append(
            f'🗓️ Falta 24 horas para {partida}. Já deixa a corneta carregando e a desculpa no jeito.'
        )
    if '30m' in avisos:
        linhas.append(
            f'⏳ Faltam 30 minutos para {partida}. Vai preparando o sofá: daqui a pouco começa a resenha.'
        )
    if '13h' in avisos:
        linhas.append(
            f'🕐 Lembrete das 13h (Brasília): {partida} ainda não foi encerrada. A corneta segue liberada.'
        )
    return '\n'.join(linhas)


async def enviar_avisos_partidas_agendados():
    """Publica lembretes de partidas futuras uma vez por servidor e canal configurado."""
    try:
        with open(DATA_PATH, 'r', encoding='utf-8') as arquivo:
            jogos = json.load(arquivo)
        if not isinstance(jogos, list):
            return
    except (OSError, json.JSONDecodeError) as error:
        print(f'[AGENDA] Não foi possível carregar as partidas futuras: {error}')
        return

    agora = datetime.datetime.now(FUSO_BRASIL)
    # O verificador roda a cada 15s; a janela curta absorve o atraso do ciclo sem
    # transformar os avisos de 24h/30min em lembretes enviados muito depois.
    janela = datetime.timedelta(seconds=60)
    async with _automatic_notifications_lock:
        for guild in bot.guilds:
            configuracao = guild_settings.get(str(guild.id), {})
            if not configuracao.get('initialized'):
                continue
            times = configuracao.get('teams') or []
            canais_ids = _canais_configurados(configuracao)
            if not times or not canais_ids:
                continue

            avisos_enviados = configuracao.setdefault('scheduled_alerts', {})
            if not isinstance(avisos_enviados, dict):
                avisos_enviados = {}
                configuracao['scheduled_alerts'] = avisos_enviados

            for jogo in jogos:
                if not isinstance(jogo, dict):
                    continue
                if not any(
                    time_corresponde(jogo.get(lado, ''), time)
                    for lado in ('mandante', 'visitante')
                    for time in times
                ):
                    continue

                avisos_devidos = _avisos_agendados_devidos(jogo, agora, janela)
                if not avisos_devidos:
                    continue

                chave_partida = _chave_partida_agendada(jogo)
                inicio = _inicio_jogo(jogo)
                chaves_novas = []
                avisos_novos = []
                for tipo_aviso in avisos_devidos:
                    data_aviso = agora.date().isoformat() if tipo_aviso == '13h' else inicio.isoformat()
                    chave_aviso = f'{chave_partida}|{tipo_aviso}|{data_aviso}'
                    if chave_aviso not in avisos_enviados:
                        chaves_novas.append(chave_aviso)
                        avisos_novos.append(tipo_aviso)
                if not chaves_novas:
                    continue

                # Grava a reserva antes do envio: se o processo reiniciar durante o envio,
                # o mesmo aviso não será disparado de novo no próximo ciclo.
                for chave_aviso in chaves_novas:
                    avisos_enviados[chave_aviso] = {
                        'status': 'pending',
                        'reserved_at': agora.isoformat(),
                    }
                _salvar_configuracoes_servidores()

                houve_envio = False
                mensagem = _mensagem_aviso_agendado(jogo, avisos_novos)
                for canal_id in canais_ids:
                    canal = bot.get_channel(canal_id)
                    if canal is None:
                        try:
                            canal = await bot.fetch_channel(canal_id)
                        except discord.HTTPException as error:
                            print(f'[AGENDA] Canal {canal_id} indisponível: {error}')
                            continue
                    try:
                        await canal.send(
                            mensagem,
                            allowed_mentions=discord.AllowedMentions.none(),
                        )
                        houve_envio = True
                    except discord.HTTPException as error:
                        print(f'[AGENDA] Falha ao enviar aviso em {canal_id}: {error}')

                if houve_envio:
                    for chave_aviso in chaves_novas:
                        avisos_enviados[chave_aviso] = {
                            'status': 'sent',
                            'sent_at': agora.isoformat(),
                        }
                else:
                    for chave_aviso in chaves_novas:
                        avisos_enviados.pop(chave_aviso, None)
                _salvar_configuracoes_servidores()


def _jogos_selecao_registrados():
    """Retorna os registros envolvendo a Seleção, sem depender do nome da competição."""
    try:
        with open(DATA_PATH, 'r', encoding='utf-8') as arquivo:
            jogos = json.load(arquivo)
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(jogos, list):
        return []
    registrados = [
        jogo for jogo in jogos
        if isinstance(jogo, dict) and any(
            time_corresponde(jogo.get(lado, ''), BRAZIL_NATIONAL_TEAM)
            for lado in ('mandante', 'visitante')
        )
    ]
    return sorted(
        registrados,
        key=lambda jogo: (str(jogo.get('data', '')), str(jogo.get('hora', ''))),
    )


def _inicio_jogo_selecao(jogo):
    try:
        inicio = datetime.datetime.strptime(
            f"{jogo.get('data', '')} {jogo.get('hora', '')}", '%Y-%m-%d %H:%M'
        )
    except (TypeError, ValueError):
        return None
    return FUSO_BRASIL.localize(inicio)


async def _exigir_configuracao_servidor(ctx):
    if ctx.guild is None:
        await ctx.send(f'{ctx.author.mention}, esse comando é coisa de servidor. Aqui no privado não tem arquibancada, pô.')
        return False
    if not guild_settings.get(str(ctx.guild.id), {}).get('initialized'):
        await ctx.send(f'{ctx.author.mention}, escolhe primeiro um time brasileiro na pergunta inicial; sem esse cadastro eu não sei quem você quer vigiar, criatura.')
        return False
    return True


def _canal_geral_de_configuracao(guild):
    """Escolhe um canal com nome de chat geral no qual o bot possa falar."""
    membro_bot = guild.me
    if membro_bot is None:
        return None

    canais = [
        canal for canal in guild.text_channels
        if {'geral', 'general'} & set(_normalizar_entrada(canal.name).split())
    ]
    canais.sort(key=lambda canal: (
        0 if _normalizar_entrada(canal.name) in {'geral', 'general'} else 1,
        0 if canal == guild.system_channel else 1,
        canal.position,
    ))
    for canal in canais:
        permissoes = canal.permissions_for(membro_bot)
        if permissoes.view_channel and permissoes.send_messages:
            return canal
    return None


async def iniciar_configuracao_servidor(guild):
    async with _setup_lock:
        chave = str(guild.id)
        configuracao = guild_settings.get(chave)
        if isinstance(configuracao, dict) and configuracao.get('initialized'):
            return
        if not isinstance(configuracao, dict):
            configuracao = {
                'teams': [],
                'channel_id': None,
                'setup_channel_id': None,
                'initialized': False,
                'prompted': False,
            }
            guild_settings[chave] = configuracao
            _salvar_configuracoes_servidores()
        else:
            configuracao.setdefault('teams', [])
            configuracao.setdefault('channel_id', None)
            configuracao.setdefault('setup_channel_id', None)
            configuracao.setdefault('initialized', False)
            configuracao.setdefault('prompted', False)

        if configuracao.get('prompted') or guild.id in _prompted_guilds:
            return

        canal = _canal_geral_de_configuracao(guild)
        if canal is None:
            print(f'[CONFIG] Sem canal geral acessível para iniciar {guild.name} ({guild.id}).')
            return

        nomes_times = ', '.join(BRAZILIAN_TEAMS)
        try:
            await canal.send(
                f'⚽ **O ResenhoBot chegou, segura essa resenha!**\n'
                f'Qual dos 12 grandes do Brasil você quer monitorar primeiro, fiscal de sofá?\n'
                f'{nomes_times}\n\n'
                f'Responde com o nome do time aqui. Depois, usa `!<nome do time>` '
                f'pra adicionar ou remover qualquer um dos 27 clubes. '
                f'Se precisar abrir esta configuração de novo, manda `!config`. '
                f'Bora, não me deixa falando sozinho.'
            )
        except discord.HTTPException as error:
            print(f'[CONFIG] Não foi possível perguntar em {guild.name}: {error}')
            return

        configuracao['setup_channel_id'] = canal.id
        configuracao['channel_id'] = canal.id
        configuracao['prompted'] = True
        _salvar_configuracoes_servidores()
        _prompted_guilds.add(guild.id)


# !config: permite consultar ou reabrir a configuração persistida deste servidor.
@bot.command(name='configresenha', aliases=[
    'config', 'configuracao', 'configuração', 'configurar',
    'configuracaoresenha', 'configuraçãoresenha', 'configurarresenha', 'setup',
])
async def configresenha(ctx):
    """Mostra ou reabre a configuração do ResenhoBot neste servidor."""
    if ctx.guild is None:
        await ctx.send('Esse comando precisa ser usado em um servidor, pô.')
        return

    chave = str(ctx.guild.id)
    configuracao = guild_settings.get(chave)
    if not isinstance(configuracao, dict):
        configuracao = {
            'teams': [],
            'channel_id': None,
            'setup_channel_id': None,
            'initialized': False,
            'prompted': False,
        }
        guild_settings[chave] = configuracao
    else:
        configuracao.setdefault('teams', [])
        configuracao.setdefault('channel_id', None)
        configuracao.setdefault('setup_channel_id', None)
        configuracao.setdefault('initialized', False)
        configuracao.setdefault('prompted', False)

    nomes_times = ', '.join(BRAZILIAN_TEAMS)
    if configuracao.get('initialized'):
        times = ', '.join(configuracao.get('teams') or []) or 'nenhum clube cadastrado'
        await ctx.send(
            f'{ctx.author.mention}, **Configuração do ResenhoBot**\n'
            f'Times monitorados neste servidor: **{times}**. Use `!<nome do time>` '
            f'para adicionar ou remover clubes. Para ver os outros comandos, manda `!ajuda`.'
        )
        return

    try:
        await ctx.send(
            f'⚽ **Vamos configurar o ResenhoBot!**\n'
            f'Qual dos 12 grandes do Brasil você quer monitorar primeiro, fiscal de sofá?\n'
            f'{nomes_times}\n\n'
            f'Responde com o nome do time aqui. Depois, usa `!<nome do time>` '
            f'pra adicionar ou remover qualquer um dos 27 clubes.'
        )
    except discord.HTTPException as error:
        print(f'[CONFIG] Não foi possível perguntar em {ctx.guild.name}: {error}')
        return

    configuracao['setup_channel_id'] = ctx.channel.id
    configuracao['channel_id'] = ctx.channel.id
    configuracao['prompted'] = True
    _salvar_configuracoes_servidores()
    _prompted_guilds.add(ctx.guild.id)


# !aqui: escolhe o canal que receberá os avisos automáticos deste servidor.
@bot.command(name='aqui')
async def aqui(ctx):
    """Define o canal atual como único destino dos avisos automáticos do servidor."""
    if ctx.guild is None:
        await ctx.send('Esse comando precisa ser usado em um servidor, pô.')
        return

    chave = str(ctx.guild.id)
    async with _automatic_notifications_lock:
        configuracao = guild_settings.get(chave)
        if not isinstance(configuracao, dict):
            configuracao = {
                'teams': [],
                'channel_id': None,
                'setup_channel_id': None,
                'initialized': False,
                'prompted': False,
            }
            guild_settings[chave] = configuracao
        configuracao['channel_id'] = ctx.channel.id
        if not configuracao.get('initialized'):
            configuracao['setup_channel_id'] = ctx.channel.id
        try:
            _salvar_configuracoes_servidores()
        except OSError as error:
            print(f'[CANAL] Não foi possível salvar o canal de {ctx.guild.name}: {error}')
            await ctx.send('Não consegui salvar este canal agora. Tenta o `!aqui` de novo daqui a pouco.')
            return

    await ctx.send(
        f'📍 Fechou, {ctx.channel.mention}! Os avisos automáticos deste servidor '
        f'ficam somente aqui. Se quiser trocar, use `!aqui` no outro canal.'
    )


async def _confirmar_remocao(ctx, time):
    chave_pendente = (ctx.guild.id, ctx.channel.id, ctx.author.id)
    if chave_pendente in _pending_team_confirmations:
        await ctx.send(f'{ctx.author.mention}, responde a confirmação anterior primeiro, ô afobado.')
        return False

    _pending_team_confirmations.add(chave_pendente)
    try:
        await ctx.send(
            f'{ctx.author.mention}, **{time}** já tá no radar. Vai tirar o time da lista ou só veio apertar botão? '
            f'Responde **sim** ou **não** (também aceito: ss, s, yes, y, nn, n, ñ, no).'
        )
        prazo = asyncio.get_running_loop().time() + 60
        while True:
            restante = prazo - asyncio.get_running_loop().time()
            if restante <= 0:
                await ctx.send('Acabou o tempo, lenda. O monitoramento segue ativo porque você sumiu.')
                return False

            resposta = await bot.wait_for(
                'message',
                check=lambda mensagem: (
                    mensagem.guild is not None
                    and mensagem.guild.id == ctx.guild.id
                    and mensagem.channel.id == ctx.channel.id
                    and mensagem.author.id == ctx.author.id
                    and not mensagem.author.bot
                ),
                timeout=restante,
            )
            valor = _normalizar_entrada(resposta.content)
            if valor in {'sim', 'ss', 's', 'yes', 'y'}:
                return True
            if valor in {'nao', 'nn', 'n', 'no'}:
                await ctx.send('Fechou, o monitoramento continua ativo. Até que enfim uma decisão sensata.')
                return False
            await ctx.send('É **sim** ou **não**, meu consagrado. Não precisa inventar moda.')
    except asyncio.TimeoutError:
        await ctx.send('Acabou o tempo, lenda. O monitoramento segue ativo porque você sumiu.')
        return False
    finally:
        _pending_team_confirmations.discard(chave_pendente)


async def processar_comando_time(ctx, time):
    configuracao = guild_settings.get(str(ctx.guild.id))
    if not configuracao or not configuracao.get('initialized'):
        await ctx.send(f'{ctx.author.mention}, responde primeiro à pergunta inicial e escolhe um time brasileiro, ô perdido.')
        return

    times = configuracao.setdefault('teams', [])
    if time in times:
        if await _confirmar_remocao(ctx, time):
            # Revalida após a espera, pois outra pessoa pode ter alterado a seleção.
            if time in times:
                times.remove(time)
                _salvar_configuracoes_servidores()
                await ctx.send(f'Pronto, **{time}** saiu do radar deste servidor. Menos um motivo pra você perder o sono, {ctx.author.mention}.')
            else:
                await ctx.send(f'**{time}** já tinha saído da lista enquanto você filosofava, {ctx.author.mention}.')
        return

    times.append(time)
    _salvar_configuracoes_servidores()
    await ctx.send(f'**{time}** entrou no radar deste servidor. Boa, {ctx.author.mention}; agora pode fiscalizar mais um clube.')

# FUNÇÕES AUXILIARES: preparam os dados e as mensagens usados pelos comandos do bot.
# Links oficiais do Flashscore por competição; as mensagens usam este mapa para abrir a página da liga.
FLASHSCORE_LEAGUE_URLS = {
    'brasileirao serie a': 'https://www.flashscore.com/football/brazil/serie-a/#/hdLUdQGi/standings/overall/',
    'italia': 'https://www.flashscore.com/football/italy/serie-a/#/CfujcOgK/standings/overall/',
    'inglaterra': 'https://www.flashscore.com/football/england/premier-league/#/CfoA8Dmm/standings/overall/',
    'franca': 'https://www.flashscore.com/football/france/ligue-1/#/CQF28KxR/standings/overall/',
    'alemanha': 'https://www.flashscore.com/football/germany/bundesliga/#/jg0MwVuC/standings/overall/',
    'espanha': 'https://www.flashscore.com/football/spain/laliga/#/dWdJXP6U/standings/overall/',
    'portugal': 'https://www.flashscore.com/football/portugal/liga-portugal/',
    'champions league': 'https://www.flashscore.com/football/europe/champions-league/#/vT1iNRGq/standings/overall/',
    'europa league': 'https://www.flashscore.com/football/europe/europa-league/#/OjQOTQKa/standings/overall/',
    'conference league': 'https://www.flashscore.com/football/europe/conference-league/#/8WHkz50k/standings/overall/',
    'copa libertadores': 'https://www.flashscore.com/football/south-america/copa-libertadores/#/SlYIvtWi/draw/',
    'libertadores': 'https://www.flashscore.com/football/south-america/copa-libertadores/#/SlYIvtWi/draw/',
    'sulamericana': 'https://www.flashscore.com/football/south-america/copa-sudamericana/#/6m37slS7/draw/',
}
GROUP_STAGE_URLS = {
    'libertadores': 'https://www.flashscore.com.br/futebol/america-do-sul/copa-libertadores/classificacao/dQHOGxvo/classificacoes/geral/',
    'sulamericana': 'https://www.flashscore.com.br/futebol/america-do-sul/copa-sul-americana/classificacao/2e6joWSr/classificacoes/geral/',
    'copa do mundo': 'https://www.flashscore.com.br/futebol/mundo/campeonato-do-mundo/classificacao/SbLsX4y7/',
}
GROUP_STAGE_TITLES = {
    'libertadores': 'Copa Libertadores',
    'sulamericana': 'Copa Sul-Americana',
    'copa do mundo': 'Copa do Mundo',
}


# Normaliza o nome da competição e gera um link Markdown seguro para exibição no Discord.
def _link_liga_flashscore(nome_liga):
    nome = str(nome_liga or '').strip()
    url = FLASHSCORE_LEAGUE_URLS.get(nome.casefold())
    texto = discord.utils.escape_markdown(nome)
    return f'[{texto}]({url})' if url else texto


# Lê o JSON do dia, aplica filtros de liga e time e ordena as partidas por horário; sem dados válidos, retorna uma lista vazia.
def jogos_do_dia(ligas=None, times=None):
    hoje = datetime.datetime.now(FUSO_BRASIL).date().isoformat()
    try:
        with open(DATA_PATH, 'r', encoding='utf-8') as arquivo:
            jogos = json.load(arquivo)
    except (OSError, json.JSONDecodeError):
        return []

    jogos_do_dia = [
        jogo for jogo in jogos
        if jogo.get('data') == hoje
        and (ligas is None or str(jogo.get('liga', '')).casefold().strip() in ligas)
        and (times is None or jogo_tem_time_filtrado(jogo, times))
    ]
    return sorted(jogos_do_dia, key=lambda jogo: jogo.get('hora', '23:59'))


# Lê os próximos jogos das competições indicadas, mantendo o filtro dos clubes configurados.
def proximos_jogos(liga, times, depois_de=None):
    agora = datetime.datetime.now(FUSO_BRASIL)
    ligas = (
        {liga.casefold().strip()}
        if isinstance(liga, str)
        else {str(item).casefold().strip() for item in liga}
    )
    try:
        with open(DATA_PATH, 'r', encoding='utf-8') as arquivo:
            jogos = json.load(arquivo)
    except (OSError, json.JSONDecodeError):
        return []

    partidas_da_competicao = []
    for jogo in jogos:
        if str(jogo.get('liga', '')).casefold().strip() not in ligas:
            continue
        if not jogo_tem_time_filtrado(jogo, times):
            continue

        try:
            inicio = datetime.datetime.strptime(
                f"{jogo['data']} {str(jogo['hora'])[:5]}",
                '%Y-%m-%d %H:%M',
            )
            inicio = FUSO_BRASIL.localize(inicio)
        except (KeyError, TypeError, ValueError):
            continue
        if depois_de is not None and inicio.date() <= depois_de:
            continue

        partidas_da_competicao.append((inicio, jogo))

    partidas_da_competicao.sort(key=lambda item: item[0])
    proximas_por_id = {}
    for time in times:
        partidas_do_time = [
            (inicio, jogo)
            for inicio, jogo in partidas_da_competicao
            if any(
                time_corresponde(str(jogo.get(nome, '')), time)
                for nome in ('mandante', 'visitante')
            )
        ]
        for inicio, jogo in partidas_do_time:
            status = str(jogo.get('tipo_status', '')).upper()
            if status == 'ENCERRADO':
                continue
            # Uma partida iniciada, mas ainda não encerrada, bloqueia a volta do mata-mata.
            if inicio < agora:
                break
            identificador = jogo.get('id') or (
                jogo.get('data'), jogo.get('hora'),
                jogo.get('mandante'), jogo.get('visitante'),
            )
            proximas_por_id[identificador] = jogo
            break

    return sorted(
        proximas_por_id.values(),
        key=lambda jogo: (jogo.get('data', ''), jogo.get('hora', '23:59')),
    )


def proximos_jogos_do_time(time, limite=3):
    """Retorna os próximos jogos futuros do clube em todas as competições coletadas."""
    agora = datetime.datetime.now(FUSO_BRASIL)
    try:
        with open(DATA_PATH, 'r', encoding='utf-8') as arquivo:
            jogos = json.load(arquivo)
    except (OSError, json.JSONDecodeError):
        return []

    futuros_por_id = {}
    for jogo in jogos:
        if not any(
            time_corresponde(str(jogo.get(lado, '')), time)
            for lado in ('mandante', 'visitante')
        ):
            continue
        if str(jogo.get('tipo_status', '')).upper() in {'ENCERRADO', 'AO_VIVO'}:
            continue
        try:
            inicio = datetime.datetime.strptime(
                f"{jogo['data']} {str(jogo['hora'])[:5]}",
                '%Y-%m-%d %H:%M',
            )
            inicio = FUSO_BRASIL.localize(inicio)
        except (KeyError, TypeError, ValueError):
            continue
        if inicio <= agora:
            continue
        identificador = jogo.get('id') or (
            jogo.get('data'), jogo.get('hora'),
            jogo.get('mandante'), jogo.get('visitante'),
        )
        futuros_por_id[identificador] = (inicio, jogo)

    return [
        jogo for _, jogo in sorted(futuros_por_id.values(), key=lambda item: item[0])[:limite]
    ]


# Envia os próximos jogos da competição em cartões com data e horário local.
async def enviar_proximos_jogos(ctx, titulo, liga, times, fala=None):
    jogos = proximos_jogos(liga, times)
    if not jogos:
        await ctx.send(embed=discord.Embed(
            title=titulo,
            description='⚠️ Não achei jogo futuro pra esse filtro. Vai descansar essa corneta um pouco, fiscal.',
            color=discord.Color.orange(),
        ), content=fala)
        return

    detalhes_por_id = await obter_detalhes_dos_jogos(jogos)
    embeds = []
    for jogo in jogos:
        mandante = discord.utils.escape_markdown(
            _nome_com_bandeira(str(jogo.get('mandante', '?')), jogo.get('liga'))
        )
        visitante = discord.utils.escape_markdown(
            _nome_com_bandeira(str(jogo.get('visitante', '?')), jogo.get('liga'))
        )
        try:
            data = datetime.datetime.strptime(
                jogo['data'], '%Y-%m-%d'
            ).strftime('%d/%m/%Y')
        except (KeyError, TypeError, ValueError):
            data = str(jogo.get('data', 'Data não informada'))
        hora = str(jogo.get('hora', '--:--'))[:5]
        nome_liga = _link_liga_flashscore(jogo.get('liga', ''))
        detalhes = detalhes_por_id.get(str(jogo.get('id')), {})
        embed = discord.Embed(
            title=titulo,
            description=(
                f'**{mandante} x {visitante}**\n'
                f'📅 {data} às {hora} (horário de Brasília)\n'
                f'🏆 {nome_liga}'
            ),
            color=discord.Color.blurple(),
        )
        adicionar_campos_local_arbitragem(embed, detalhes)
        embeds.append(embed)

    # O Discord aceita até 10 embeds por mensagem.
    for inicio in range(0, len(embeds), 10):
        await ctx.send(
            content=fala if inicio == 0 else None,
            embeds=embeds[inicio:inicio + 10],
        )


async def enviar_proximos_jogos_do_time(ctx, time):
    jogos = proximos_jogos_do_time(time, limite=3)
    if not jogos:
        await ctx.send(embed=discord.Embed(
            title=f'Próximos jogos de {_nome_com_bandeira(time)}',
            description='⚠️ Não achei jogo futuro desse clube nos dados carregados. A tabela tá mais vazia que teu argumento, pô.',
            color=discord.Color.orange(),
        ), content=f'{ctx.author.mention}, procurei e não veio jogo nenhum.')
        return

    detalhes_por_id = await obter_detalhes_dos_jogos(jogos)
    embeds = []
    for jogo in jogos:
        mandante = discord.utils.escape_markdown(
            _nome_com_bandeira(str(jogo.get('mandante', '?')), jogo.get('liga'))
        )
        visitante = discord.utils.escape_markdown(
            _nome_com_bandeira(str(jogo.get('visitante', '?')), jogo.get('liga'))
        )
        try:
            data = datetime.datetime.strptime(
                jogo['data'], '%Y-%m-%d'
            ).strftime('%d/%m/%Y')
        except (KeyError, TypeError, ValueError):
            data = str(jogo.get('data', 'Data não informada'))
        hora = str(jogo.get('hora', '--:--'))[:5]
        nome_liga = _link_liga_flashscore(jogo.get('liga', ''))
        detalhes = detalhes_por_id.get(str(jogo.get('id')), {})
        embed = discord.Embed(
            title=f'Próximos jogos de {_nome_com_bandeira(time)}',
            description=(
                f'**{mandante} x {visitante}**\n'
                f'📅 {data} às {hora} (horário de Brasília)\n'
                f'🏆 {nome_liga}'
            ),
            color=discord.Color.blurple(),
        )
        adicionar_campos_local_arbitragem(embed, detalhes)
        embeds.append(embed)

    await ctx.send(
        content=(
            f'{ctx.author.mention}, lá vem você secar **{time}**. '
            'Aqui estão os próximos três jogos; tenta não sofrer antes da hora.'
        ),
        embeds=embeds,
    )


async def enviar_fase_grupos(ctx, torneio):
    loop = asyncio.get_running_loop()
    try:
        linhas = await loop.run_in_executor(
            None, obter_classificacao_fase_grupos, torneio
        )
    except Exception as error:
        print(f'[FLASHScore] Falha ao consultar grupos de {torneio}: {error}')
        await ctx.send(embed=discord.Embed(
            title=f'Fase de grupos · {GROUP_STAGE_TITLES[torneio]}',
            description='Não consegui carregar a classificação agora. Dá um tempo e tenta de novo, ô apressado.',
            color=discord.Color.orange(),
            url=GROUP_STAGE_URLS[torneio],
        ), content=f'{ctx.author.mention}, o Flashscore resolveu dar trabalho.')
        return

    if not linhas:
        await ctx.send(embed=discord.Embed(
            title=f'Fase de grupos · {GROUP_STAGE_TITLES[torneio]}',
            description=(
                'A classificação da fase de grupos ainda não apareceu. Até a tabela tá te deixando no vácuo. '
                f'[Abrir no Flashscore]({GROUP_STAGE_URLS[torneio]})'
            ),
            color=discord.Color.orange(),
        ), content=f'{ctx.author.mention}, por enquanto não tem tabela pra mostrar.')
        return

    grupos = {}
    for linha in linhas:
        grupos.setdefault(linha['grupo'], []).append(linha)

    embed = discord.Embed(
        title=f'Fase de grupos · {GROUP_STAGE_TITLES[torneio]}',
        description=(
            f'[Classificação completa no Flashscore]({GROUP_STAGE_URLS[torneio]})\n'
            '`J` jogos · `V` vitórias · `E` empates · `D` derrotas · `SG` saldo · `P` pontos'
        ),
        color=discord.Color.blurple(),
    )
    for nome_grupo, times in sorted(grupos.items()):
        times.sort(key=lambda linha: int(linha['posicao']) if linha['posicao'].isdigit() else 99)
        tabela = '\n'.join(
            f"**{linha['posicao']}. {_nome_com_bandeira(linha['time'], torneio)}** — "
            f"{linha['pontos']} pts · {linha['jogos']}J "
            f"({linha['vitorias']}V {linha['empates']}E {linha['derrotas']}D) · "
            f"{linha['gols']} gols · SG {linha['saldo']}"
            for linha in times
        )
        embed.add_field(name=nome_grupo, value=tabela or 'Sem dados', inline=False)
    await ctx.send(
        content=f'{ctx.author.mention}, tá aí a classificação. Já pode voltar a cornetar com dados na mão.',
        embed=embed,
    )


# Converte cada partida em embed e separa os resultados por situação.
async def formatar_tabelas_jogos(jogos, titulo):
    grupos = (
        ('ENCERRADO', '🏁 Partida encerrada', discord.Color.dark_grey()),
        ('AO_VIVO', '🔴 Partida ao vivo', discord.Color.green()),
        ('FUTURO', '🕒 Partida futura', discord.Color.blurple()),
    )
    detalhes_por_id = await obter_detalhes_dos_jogos(jogos)
    embeds = []
    for status, titulo_status, cor in grupos:
        partidas = [
            jogo for jogo in jogos
            if (
                str(jogo.get('tipo_status', '')).upper() == status
                if status != 'FUTURO'
                else str(jogo.get('tipo_status', '')).upper() not in {'ENCERRADO', 'AO_VIVO'}
            )
        ]
        if not partidas:
            continue

        for jogo in partidas:
            mandante = discord.utils.escape_markdown(
                _nome_com_bandeira(str(jogo.get('mandante', '?')), jogo.get('liga'))
            )
            visitante = discord.utils.escape_markdown(
                _nome_com_bandeira(str(jogo.get('visitante', '?')), jogo.get('liga'))
            )
            placar = str(jogo.get('placar', 'x'))
            hora = str(jogo.get('hora', '--:--'))[:5]
            data = str(jogo.get('data', ''))
            hoje = datetime.datetime.now(FUSO_BRASIL).date().isoformat()
            if data and data != hoje:
                try:
                    data = datetime.datetime.strptime(data, '%Y-%m-%d').strftime('%d/%m/%Y')
                except ValueError:
                    pass
                horario = f'📅 {data} · 🕒 {hora}'
            else:
                horario = f'🕒 {hora}'
            liga = _link_liga_flashscore(jogo.get('liga', '')) or 'Competição não informada'
            status_exibido = str(jogo.get('status', '')).strip()
            detalhe_liga = f'🏆 {liga}'
            if status_exibido:
                detalhe_liga += f' · {discord.utils.escape_markdown(status_exibido)}'
            detalhes = detalhes_por_id.get(str(jogo.get('id')), {})

            embed = discord.Embed(
                title=f'{titulo_status} · {titulo}',
                description=(
                    f'**{mandante} {placar} {visitante}**\n'
                    f'{horario}\n'
                    f'{detalhe_liga}'
                ),
                color=cor,
            )
            adicionar_campos_local_arbitragem(embed, detalhes)
            embeds.append(embed)

    if not embeds:
        return [discord.Embed(
            title=titulo,
            description='⚠️ Nenhum jogo encontrado pra esse filtro. A bola não vai rolar só porque você tá encarando a tela, fiscal de sofá.',
            color=discord.Color.orange(),
        )]
    return embeds


# Centraliza os comandos de jogos e envia os cartões em lotes.
async def enviar_tabela_do_dia(
    ctx, titulo, ligas=None, times=None, incluir_proximos=False, fala=None
):
    # `times` define o alcance da consulta; None significa todas as partidas da liga, sem filtro de clube.
    jogos = jogos_do_dia(ligas, times)
    if incluir_proximos and times:
        data_hoje = datetime.datetime.now(FUSO_BRASIL).date()
        jogos.extend(proximos_jogos(ligas, times, depois_de=data_hoje))
        jogos_unicos = {}
        for jogo in jogos:
            identificador = jogo.get('id') or (
                jogo.get('data'), jogo.get('hora'),
                jogo.get('mandante'), jogo.get('visitante'),
            )
            jogos_unicos[identificador] = jogo
        jogos = sorted(
            jogos_unicos.values(),
            key=lambda jogo: (jogo.get('data', ''), jogo.get('hora', '23:59')),
        )
    embeds = await formatar_tabelas_jogos(jogos, titulo)
    # Discord aceita até 10 embeds por mensagem; os blocos respeitam o limite e mostram a fala só uma vez.
    for inicio in range(0, len(embeds), 10):
        await ctx.send(
            content=fala if inicio == 0 else None,
            embeds=embeds[inicio:inicio + 10],
        )


# EVENTOS DO DISCORD: inicializa os processos que dependem da conexão do cliente.
# Registra o evento chamado pelo Discord quando a sessão fica pronta.

async def _atualizar_jogos_completos_background():
    try:
        await asyncio.get_running_loop().run_in_executor(None, atualizar_arquivo)
    except Exception as error:
        print(f"[LOOP] Falha na atualização completa dos jogos: {error}")


async def _atualizar_detalhes_background(jogos):
    try:
        await obter_detalhes_dos_jogos(jogos)
        print(f"[PARTIDA] Detalhes verificados para {len(jogos)} jogo(s) ativo(s).")
    except Exception as error:
        print(f"[PARTIDA] Falha ao atualizar detalhes dos jogos: {error}")


@bot.event
async def on_ready():
    try:
        removidos = limpar_cache_consultas()
        print(
            f"[PARTIDA] Cache antigo limpo ({removidos} registro(s)); "
            "detalhes recentes e estádios cadastrados preservados."
        )
    except OSError as error:
        print(f"[PARTIDA] Não foi possível revisar o cache de detalhes: {error}")

    if not monitoring_loop.is_running():
        monitoring_loop.start()
    if not scheduled_notifications_loop.is_running():
        scheduled_notifications_loop.start()
    print(f"Sucesso! Bot conectado como: {bot.user.name}")


@bot.event
async def on_guild_join(guild):
    await iniciar_configuracao_servidor(guild)


@bot.event
async def on_message(message):
    if message.author.bot or message.guild is None:
        await bot.process_commands(message)
        return

    chave_pendente = (message.guild.id, message.channel.id, message.author.id)
    if chave_pendente in _pending_team_confirmations:
        # A resposta é consumida pelo wait_for da confirmação, sem virar outro comando.
        return

    configuracao = guild_settings.get(str(message.guild.id), {})
    if not configuracao.get('initialized'):
        canal_inicial = configuracao.get('setup_channel_id')
        if canal_inicial == message.channel.id:
            texto = message.content.strip()
            if texto.startswith('!'):
                texto = texto[1:].strip()
            time = _resolver_time(texto)
            if time in BRAZILIAN_TEAM_SET:
                configuracao['teams'] = [time]
                configuracao['channel_id'] = canal_inicial
                configuracao['initialized'] = True
                configuracao['prompted'] = False
                _salvar_configuracoes_servidores()
                await message.channel.send(
                    f'{message.author.mention}, **{time}** entrou no radar deste servidor. '
                    f'Use `!<nome do time>` pra adicionar outros clubes, ô gerente de sofá.'
                )
                return
            if time in EUROPEAN_TEAMS:
                await message.channel.send(
                    'A seleção inicial tem que ser um dos 12 grandes do Brasil. '
                    'Depois você adiciona europeu com `!<nome do time>`. Calma, apressadinho.'
                )
                return

    conteudo = message.content.strip()
    torneio = _extrair_comando_fase_grupos(conteudo)
    if torneio is not None:
        contexto = await bot.get_context(message)
        if not torneio:
            await message.channel.send(
                f'{message.author.mention}, fala o torneio, meu consagrado: `!fasegrupos libertadores`, '
                '`!fasegrupos sulamericana` ou `!fg copa do mundo`.'
            )
            return
        if not await _exigir_configuracao_servidor(contexto):
            return
        await enviar_fase_grupos(contexto, torneio)
        return

    time_jogos = _resolver_comando_jogos_time(conteudo)
    if time_jogos:
        contexto = await bot.get_context(message)
        # Consulta manual é independente do filtro; o filtro continua valendo para o monitoramento automático.
        await enviar_proximos_jogos_do_time(contexto, time_jogos)
        return

    if conteudo.startswith('!'):
        time = _resolver_time(conteudo[1:].strip())
        if time:
            await processar_comando_time(await bot.get_context(message), time)
            return

    await bot.process_commands(message)

# COMANDOS DISCORD: cada função abaixo implementa uma ação disponível pelo prefixo !.
# !salve: responde ao cumprimento com a zoeira leve que dá o tom do bot.
class ClassificacaoLigaView(discord.ui.View):
    """HUD paginado da classificação, controlado por quem chamou o comando."""

    def __init__(self, autor_id, chave_liga, linhas):
        super().__init__(timeout=300)
        self.autor_id = autor_id
        self.chave_liga = chave_liga
        self.liga = LIGAS_CLASSIFICACAO[chave_liga]
        self.linhas = linhas
        self.pagina = 0
        self.mensagem = None

        self.botao_anterior = discord.ui.Button(
            label='⬅️ Anterior', style=discord.ButtonStyle.secondary, disabled=True
        )
        self.botao_proximo = discord.ui.Button(
            label='Próximo ➡️', style=discord.ButtonStyle.secondary,
            disabled=len(linhas) <= 10,
        )
        self.botao_anterior.callback = self._pagina_anterior
        self.botao_proximo.callback = self._pagina_proxima
        self.add_item(self.botao_anterior)
        self.add_item(self.botao_proximo)

    @property
    def total_paginas(self):
        return max(1, (len(self.linhas) + 9) // 10)

    def _zona_da_posicao(self, posicao):
        zonas = self.liga.get('zonas', ())
        for zona in zonas:
            ultimas = zona.get('ultimas')
            if ultimas and posicao > len(self.linhas) - ultimas:
                return zona
        for zona in zonas:
            inicio, fim = zona.get('posicoes', (0, -1))
            if inicio <= posicao <= fim:
                return zona
        return None

    def _marcador_zona(self, posicao):
        zona = self._zona_da_posicao(posicao)
        if zona is None:
            return ' '
        return f"\x1b[{zona['cor']}m▌\x1b[0m"

    @staticmethod
    def _rotulo_posicoes_zona(zona):
        if zona.get('ultimas'):
            return f"últimos {zona['ultimas']}"
        inicio, fim = zona['posicoes']
        if inicio == fim:
            return f'{inicio}º'
        return f'{inicio}º–{fim}º'

    def criar_embed(self):
        inicio = self.pagina * 10
        fim = min(inicio + 10, len(self.linhas))
        linhas_pagina = self.linhas[inicio:fim]
        zonas = self.liga.get('zonas', ())
        usa_indicadores = bool(zonas)
        tabela = [
            f"{'  ' if usa_indicadores else ''}"
            f"{'POS':>3} {'TIME':<19} {'J':>2} {'V':>2} {'E':>2} {'D':>2} {'G':>5} {'SG':>4} {'PTS':>3}"
        ]
        for linha in linhas_pagina:
            time = linha['time'][:19]
            saldo = str(linha['saldo'])
            if saldo.isdigit() and int(saldo) > 0:
                saldo = f'+{saldo}'
            linha_formatada = (
                f"{linha['posicao']:>3} {time:<19} "
                f"{linha['jogos']:>2} {linha['vitorias']:>2} "
                f"{linha['empates']:>2} {linha['derrotas']:>2} "
                f"{linha['gols']:>5} {saldo:>4} {linha['pontos']:>3}"
            )
            if usa_indicadores:
                marcador = self._marcador_zona(linha['posicao'])
                tabela.append(f'{marcador} {linha_formatada}')
            else:
                tabela.append(linha_formatada)

        if usa_indicadores:
            tabela.append('')
            tabela.extend(
                f"\x1b[{zona['cor']}m▌\x1b[0m {zona['nome']} · "
                f"{self._rotulo_posicoes_zona(zona)}"
                for zona in zonas
            )

        embed = discord.Embed(
            title=f"🏆 {self.liga['nome']} · Classificação",
            description=(
                f"```{'ansi' if usa_indicadores else 'text'}\n"
                + '\n'.join(tabela)
                + '\n```'
            ),
            color=discord.Color.gold(),
            url=self.liga['url'],
        )
        horario = datetime.datetime.now(FUSO_BRASIL).strftime('%d/%m/%Y %H:%M')
        embed.set_footer(
            text=f'Posições {inicio + 1}–{fim} de {len(self.linhas)} · Flashscore · Atualizado em {horario}'
        )
        return embed

    def _atualizar_botoes(self):
        self.botao_anterior.disabled = self.pagina == 0
        self.botao_proximo.disabled = self.pagina >= self.total_paginas - 1

    async def _mudar_pagina(self, interaction, pagina):
        if interaction.user.id != self.autor_id:
            await interaction.response.send_message(
                'Só quem pediu essa tabela pode usar as setas.', ephemeral=True
            )
            return

        self.pagina = max(0, min(pagina, self.total_paginas - 1))
        self._atualizar_botoes()
        await interaction.response.edit_message(embed=self.criar_embed(), view=self)

    async def _pagina_anterior(self, interaction):
        await self._mudar_pagina(interaction, self.pagina - 1)

    async def _pagina_proxima(self, interaction):
        await self._mudar_pagina(interaction, self.pagina + 1)

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True
        if self.mensagem is not None:
            try:
                await self.mensagem.edit(view=self)
            except discord.HTTPException:
                pass


@bot.command(name='tabela', aliases=['classificacao', 'classificação', 'standings'])
async def tabela_liga(ctx, *, liga=None):
    if not liga:
        opcoes = ', '.join(item['nome'] for item in LIGAS_CLASSIFICACAO.values())
        await ctx.send(
            f'Use `!tabela <liga>`. Ligas disponíveis: {opcoes}.\n'
            'Exemplos: `!tabela brasileirão`, `!tabela PL`, `!tabela inglesão`, '
            '`!tabela laliga`, `!tabela liga alemã` ou `!tabela francesão`.'
        )
        return

    chave_liga = localizar_liga(liga)
    if chave_liga is None:
        opcoes = ', '.join(item['nome'] for item in LIGAS_CLASSIFICACAO.values())
        await ctx.send(f'Não reconheci essa liga. Escolha uma destas: {opcoes}.')
        return

    try:
        linhas = await obter_classificacao_liga(chave_liga)
    except (RuntimeError, ValueError) as erro:
        await ctx.send(f'Não consegui carregar essa classificação agora: {erro}')
        return

    view = ClassificacaoLigaView(ctx.author.id, chave_liga, linhas)
    view.mensagem = await ctx.send(embed=view.criar_embed(), view=view)


@bot.command()
async def salve(ctx):
    await ctx.send(f'Coe {ctx.author.mention}, firmeza? Chegou o fiscal de sofá. Manda a resenha aí, porra. 😎✌🏿')

# !ajuda: publica a lista de comandos e resume como os resultados são exibidos.
@bot.command()
async def ajuda(ctx):
    # Explica a diferença entre consultar jogos e escolher quais clubes recebem alertas automáticos.
    help_text = (
        f"Salve, {ctx.author.mention}! Tá perdido nos comando, né? Respira e escolhe aí, fiscal de sofá. 😎\n\n"
        "Comandos disponíveis:\n"
        "`!configresenha`, `!config`, `!configuração` ou `!configurar` - Abre a configuração do servidor.\n"
        "`!aqui` - Define este canal como destino único dos avisos automáticos.\n"
        "`!salve` - Ganha um salve de volta, sortudo.\n"
        "`!ajuda` - Mostra essa lista, já que a memória falhou.\n\n"
        "`!<nome do time>` - Liga ou desliga o monitoramento automático do clube neste servidor.\n"
        "`!jogos<nome do time>` - Mostra os próximos 3 jogos de qualquer um dos 27 clubes, mesmo fora do filtro.\n"
        "`!jogos` ou `!jogoshoje` - Jogos de hoje dos clubes monitorados neste servidor.\n"
        "`!jogos27`, `!jogostodos` ou `!jogos27times` - Jogos de hoje de todos os 27 clubes, ignorando o filtro.\n"
        "`!jogossulamericanos` - Jogos de hoje e o próximo jogo futuro dos brasileiros monitorados.\n"
        "`!jogoseuropeus` - Jogos de hoje e o próximo jogo futuro dos europeus monitorados.\n\n"
        "`!jogoschampions`, `!jogosucl` ou `!ucl` - Próximos jogos da Champions League entre os clubes monitorados.\n"
        "`!jogoseuropaleague`, `!jogoseuroleague` ou `!euroleague` - Próximos jogos da Europa League entre os monitorados.\n"
        "`!jogosconf`, `!conf` ou `!conferenceleague` - Próximos jogos da Conference League entre os monitorados.\n"
        "`!jogosliberta`, `!libertadores` ou `!liberta` - Próximos jogos da Libertadores entre os brasileiros monitorados.\n"
        "`!fasegrupos<torneio>` ou `!fg<torneio>` - Classificação da Libertadores, Sul-Americana ou Copa do Mundo.\n\n"
        "`!tabela <liga>` - Classificação do Brasileirão, Premier League, LaLiga, Serie A, Bundesliga ou Ligue 1. Use as setas no HUD para avançar entre as posições.\n"
        "Nos resultados de hoje, jogo encerrado mostra o placar; ao vivo, o placar atualizado pelo Flashscore. "
        "Agora escolhe um comando e para de me encarar, pô."
    )
    # Envia a mensagem de ajuda no canal
    await ctx.send(help_text)


# !datafifa / !df: publica o aviso de data FIFA sob demanda.
@bot.command(aliases=['df'])
async def datafifa(ctx):
    await ctx.send(AVISO_SELECAO_BRASILEIRA)


# !selecao e apelidos: lista as partidas da Seleção registradas na coleta do Flashscore.
@bot.command(aliases=[
    'seleção', 'seleçãocanarinho', 'seleçãobrasileira',
    'canarinho', 'seleçãobostileira',
])
async def selecao(ctx):
    jogos = _jogos_selecao_registrados()
    if not jogos:
        await ctx.send('sem jogo da seleção por enquanto...GRAÇAS A DEUS!!')
        return

    linhas = ['**Jogos registrados da Seleção Brasileira:**']
    for jogo in jogos[-20:]:
        inicio = _inicio_jogo_selecao(jogo)
        data_hora = inicio.strftime('%d/%m/%Y às %H:%M') if inicio else 'Data não informada'
        mandante = str(jogo.get('mandante', '?'))
        visitante = str(jogo.get('visitante', '?'))
        status = str(jogo.get('tipo_status', '')).upper()
        placar = str(jogo.get('placar', 'x')).strip()
        resumo = f' · **{placar}**' if placar and placar.casefold() != 'x' else ''
        situacao = ' · encerrado' if status == 'ENCERRADO' else (
            ' · ao vivo' if status == 'AO_VIVO' else ''
        )
        linhas.append(f'• {data_hora} — {mandante} x {visitante}{resumo}{situacao}')

    mensagem = '\n'.join(linhas)
    for inicio in range(0, len(mensagem), 1900):
        await ctx.send(mensagem[inicio:inicio + 1900])

# !jogos / !jogoshoje: consulta os jogos de hoje dos times que este servidor escolheu monitorar.
@bot.command(aliases=['jogoshoje'])
async def jogos(ctx):
    if not await _exigir_configuracao_servidor(ctx):
        return
    await enviar_tabela_do_dia(
        ctx,
        'Jogos de hoje · clubes monitorados',
        times=_times_do_servidor(ctx.guild.id),
        fala=f'{ctx.author.mention}, catei os jogos dos times no radar deste servidor. Aí, fiscal de sofá.',
    )


# Consulta os jogos de hoje de todos os clubes cadastrados, sem depender da seleção deste servidor.
@bot.command(aliases=['jogostodos', 'jogos27times'])
async def jogos27(ctx):
    await enviar_tabela_do_dia(
        ctx,
        'Jogos de hoje · os 27 clubes',
        times=ELIGIBLE_TEAMS,
        fala=f'{ctx.author.mention}, aqui estão os jogos de hoje dos 27 clubes. Sim, até os que você esqueceu, cacete.',
    )


# !jogossulamericanos: mostra hoje e o próximo jogo futuro dos clubes brasileiros monitorados.
@bot.command(aliases=['sulamericanos'])
async def jogossulamericanos(ctx):
    if not await _exigir_configuracao_servidor(ctx):
        return
    await enviar_tabela_do_dia(
        ctx,
        'Futebol sul-americano: hoje e próximos jogos',
        SOUTH_AMERICAN_LEAGUES,
        _times_do_servidor(ctx.guild.id, 'brasil'),
        incluir_proximos=True,
        fala=f'{ctx.author.mention}, aqui vai a agenda dos brasileiros no radar. Já separa a corneta.',
    )


# !jogoseuropeus: mostra hoje e o próximo jogo futuro dos clubes europeus monitorados.
@bot.command(aliases=['europeus'])
async def jogoseuropeus(ctx):
    if not await _exigir_configuracao_servidor(ctx):
        return
    await enviar_tabela_do_dia(
        ctx,
        'Futebol europeu: hoje e próximos jogos',
        EUROPEAN_LEAGUES,
        _times_do_servidor(ctx.guild.id, 'europa'),
        incluir_proximos=True,
        fala=f'{ctx.author.mention}, agenda europeia na mão. Não confunde fuso e passa vergonha, hein.',
    )


# As consultas por competição continuam limitadas aos clubes monitorados neste servidor.
@bot.command(aliases=['jogosucl', 'ucl'])
async def jogoschampions(ctx):
    if not await _exigir_configuracao_servidor(ctx):
        return
    await enviar_proximos_jogos(
        ctx, 'Próximos jogos da Champions League', 'champions league',
        _times_do_servidor(ctx.guild.id, 'europa'),
        fala=f'{ctx.author.mention}, olha a Champions aí. Se teu time pipocar, não põe a culpa no bot.',
    )


@bot.command(aliases=['jogoseuroleague', 'jogoseuro', 'euroleague'])
async def jogoseuropaleague(ctx):
    if not await _exigir_configuracao_servidor(ctx):
        return
    await enviar_proximos_jogos(
        ctx, 'Próximos jogos da Europa League', 'europa league',
        _times_do_servidor(ctx.guild.id, 'europa'),
        fala=f'{ctx.author.mention}, agenda da Europa League na mão. Vai cornetar com responsabilidade, hein.',
    )


@bot.command(aliases=[
    'jogoscoferenceleague', 'jogosconferenceleague', 'conf', 'conferenceleague'
])
async def jogosconf(ctx):
    if not await _exigir_configuracao_servidor(ctx):
        return
    await enviar_proximos_jogos(
        ctx, 'Próximos jogos da Conference League', 'conference league',
        _times_do_servidor(ctx.guild.id, 'europa'),
        fala=f'{ctx.author.mention}, toma aí a Conference League. Não vale fingir que já conhecia todo mundo.',
    )


@bot.command(aliases=['jogoslibertadores', 'libertadores', 'liberta'])
async def jogosliberta(ctx):
    if not await _exigir_configuracao_servidor(ctx):
        return
    await enviar_proximos_jogos(
        ctx, 'Próximos jogos da Copa Libertadores', 'libertadores',
        _times_do_servidor(ctx.guild.id, 'brasil'),
        fala=f'{ctx.author.mention}, aqui está a Libertadores dos brasileiros monitorados. Prepara a corneta, meu consagrado.',
    )


# A agenda roda a cada 15 s para enviar lembretes de 24 h/30 min dentro da janela
# prevista; o estado persistente impede repetir o mesmo lembrete.
@tasks.loop(seconds=15)
async def scheduled_notifications_loop():
    try:
        await enviar_avisos_partidas_agendados()
    except Exception as error:
        print(f'[AGENDA] Falha ao verificar avisos de partidas futuras: {error}')


# A cada CHECK_INTERVAL (15 s), atualiza o feed e avisa apenas novos inícios,
# gols e marcos de período das partidas dos times filtrados em cada servidor.
@tasks.loop(seconds=CHECK_INTERVAL)
async def monitoring_loop():
    global _aviso_selecao_verificado_nesta_execucao
    global _ultima_atualizacao_completa, _ultima_atualizacao_detalhes
    global _tarefa_atualizacao_completa, _tarefa_atualizacao_detalhes
    loop = asyncio.get_running_loop()
    jogos = []

    try:
        with open(DATA_PATH, 'r', encoding='utf-8') as arquivo:
            jogos = json.load(arquivo)
        if not isinstance(jogos, list):
            jogos = []
        jogos = await loop.run_in_executor(
            None, atualizar_placares_ao_vivo, jogos
        )
        await _monitorar_partidas_ao_vivo(jogos)
    except (OSError, json.JSONDecodeError) as error:
        print(f"[AO VIVO] Não foi possível carregar os jogos monitorados: {error}")
    except Exception as error:
        print(f"[AO VIVO] Falha ao verificar os marcos das partidas: {error}")

    agora_loop = loop.time()
    if (
        (_tarefa_atualizacao_completa is None or _tarefa_atualizacao_completa.done())
        and agora_loop - _ultima_atualizacao_completa >= _INTERVALO_ATUALIZACAO_COMPLETA
    ):
        _ultima_atualizacao_completa = agora_loop
        _tarefa_atualizacao_completa = asyncio.create_task(
            _atualizar_jogos_completos_background()
        )

    try:
        jogos_ativos = [
            jogo for jogo in jogos
            if isinstance(jogo, dict)
            and str(jogo.get('tipo_status', '')).upper() != 'ENCERRADO'
        ]
        agora_detalhes = loop.time()
        if (
            jogos_ativos
            and (_tarefa_atualizacao_detalhes is None or _tarefa_atualizacao_detalhes.done())
            and agora_detalhes - _ultima_atualizacao_detalhes >= _INTERVALO_ATUALIZACAO_DETALHES
        ):
            _ultima_atualizacao_detalhes = agora_detalhes
            _tarefa_atualizacao_detalhes = asyncio.create_task(
                _atualizar_detalhes_background(jogos_ativos)
            )
    except (OSError, json.JSONDecodeError) as error:
        print(f"[PARTIDA] NÃ£o foi possÃ­vel carregar os jogos para atualizar detalhes: {error}")
    except Exception as error:
        print(f"[PARTIDA] Falha ao atualizar detalhes dos jogos ativos: {error}")

    # A Data FIFA é avisada uma vez por inicialização quando houver jogo da Seleção
    # registrado para menos de 7 dias; a publicação respeita os canais configurados.
    if not _aviso_selecao_verificado_nesta_execucao:
        try:
            agora = datetime.datetime.now(FUSO_BRASIL)
            proximos = [
                inicio
                for jogo in _jogos_selecao_registrados()
                if str(jogo.get('tipo_status', '')).upper() == 'FUTURO'
                and (inicio := _inicio_jogo_selecao(jogo)) is not None
                and inicio > agora
            ]
            if proximos:
                horas_restantes = (min(proximos) - agora).total_seconds() / 3600
                if horas_restantes < 168:
                    _aviso_selecao_verificado_nesta_execucao = True
                    for guild in bot.guilds:
                        configuracao = guild_settings.get(str(guild.id), {})
                        if not configuracao.get('initialized'):
                            continue
                        for canal_id in _canais_configurados(configuracao):
                            async with _automatic_notifications_lock:
                                if canal_id not in _canais_configurados(
                                    guild_settings.get(str(guild.id), {})
                                ):
                                    continue
                                canal = bot.get_channel(canal_id)
                                if canal is None:
                                    try:
                                        canal = await bot.fetch_channel(canal_id)
                                    except discord.HTTPException:
                                        continue
                                try:
                                    await canal.send(AVISO_SELECAO_BRASILEIRA)
                                except discord.HTTPException as error:
                                    print(f'[SELEÇÃO] Falha ao enviar aviso em {canal_id}: {error}')
                _aviso_selecao_verificado_nesta_execucao = True
        except Exception as error:
            print(f'[SELEÇÃO] Não foi possível avaliar o aviso de data FIFA: {error}')

    # Cada servidor recebe alertas apenas dos clubes que selecionou para monitoramento.
    for guild in bot.guilds:
        configuracao = guild_settings.get(str(guild.id), {})
        if not configuracao.get('initialized'):
            continue
        canais_ids = _canais_configurados(configuracao)
        if not canais_ids:
            continue

        times_brasileiros = _times_do_servidor(guild.id, 'brasil')
        times_europeus = _times_do_servidor(guild.id, 'europa')
        for canal_id in canais_ids:
            async with _automatic_notifications_lock:
                if canal_id not in _canais_configurados(
                    guild_settings.get(str(guild.id), {})
                ):
                    continue
                try:
                    await verificar_resenha(
                        bot=bot,
                        alert_channel_id=canal_id,
                        # Os gols e marcos ao vivo agora são centralizados acima;
                        # os argumentos vazios preservam os avisos de próximos jogos.
                        rival_teams=[],
                        european_teams=[],
                        proximo_jogo_europeu_func=(
                            lambda: obter_proximo_jogo_european_teams(
                                times_filtro=times_europeus
                            )
                        ) if times_europeus else None,
                        proximo_jogo_brasileiro_func=(
                            lambda: obter_proximo_jogo_brasileirao(
                                times_filtro=times_brasileiros
                            )
                        ) if times_brasileiros else None,
                        state_key=f'{guild.id}:{canal_id}',
                    )
                except Exception as error:
                    print(f"[LOOP] Falha ao verificar a resenha em {guild.name}: {error}")


# Inicialização: valida a credencial antes de conectar o cliente ao Discord.
if not DISCORD_TOKEN:
    raise RuntimeError("Defina DISCORD_TOKEN no ambiente ou no arquivo .env.")
bot.run(DISCORD_TOKEN)
# Configure DISCORD_TOKEN no arquivo .env para autenticar o bot no Discord.
