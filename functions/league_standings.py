"""Consulta e interpreta as tabelas das ligas no Flashscore."""

import asyncio
import re
import time
import unicodedata

import aiohttp


LIGAS_CLASSIFICACAO = {
    'brasileirao': {
        'nome': 'Brasileirão Série A',
        'feed_id': 'hdLUdQGi',
        'zonas': (
            {'nome': 'Libertadores', 'posicoes': (1, 4), 'cor': '32'},
            {'nome': 'Pré-Libertadores', 'posicoes': (5, 5), 'cor': '92'},
            {'nome': 'Sul-Americana', 'posicoes': (6, 11), 'cor': '33'},
            {'nome': 'Rebaixamento', 'ultimas': 4, 'cor': '31'},
        ),
        'url': 'https://www.flashscore.com.br/futebol/brasil/brasileirao-serie-a/classificacao/hdLUdQGi/classificacoes/geral/',
        'aliases': (
            'brasileirao', 'brasileirão', 'brasileirão série a',
            'brasileirão a', 'serie a brasil', 'série a brasileira',
            'série a do brasileirão', 'campeonato brasileiro',
            'liga brasileira', 'brasil',
        ),
    },
    'premier-league': {
        'nome': 'Premier League',
        'feed_id': 'CfoA8Dmm',
        'zonas': (
            {'nome': 'UCL', 'posicoes': (1, 4), 'cor': '38;5;33'},
            {'nome': 'Europa League', 'posicoes': (5, 5), 'cor': '38;5;180'},
            {'nome': 'Conference League', 'posicoes': (6, 6), 'cor': '38;5;64'},
        ),
        'url': 'https://www.flashscore.com/football/england/premier-league/standings/CfoA8Dmm/live-standings/',
        'aliases': (
            'premier league', 'premier', 'pl', 'epl', 'inglêsão',
            'inglesão', 'inglês', 'liga inglesa', 'liga da inglaterra',
            'campeonato inglês', 'futebol inglês', 'english premier league',
            'england', 'inglaterra',
        ),
    },
    'laliga': {
        'nome': 'LaLiga',
        'feed_id': 'dWdJXP6U',
        'zonas': (
            {'nome': 'UCL', 'posicoes': (1, 4), 'cor': '38;5;33'},
            {'nome': 'Europa League', 'posicoes': (5, 5), 'cor': '38;5;180'},
            {'nome': 'Conference League', 'posicoes': (6, 6), 'cor': '38;5;64'},
        ),
        'url': 'https://www.flashscore.com/football/spain/laliga/standings/dWdJXP6U/live-standings/',
        'aliases': (
            'laliga', 'la liga', 'liga espanhola', 'liga da espanha',
            'campeonato espanhol', 'espanholão', 'espanhol',
            'la liga ea sports', 'espanha', 'spain',
        ),
    },
    'serie-a': {
        'nome': 'Serie A',
        'feed_id': 'CfujcOgK',
        'zonas': (
            {'nome': 'UCL', 'posicoes': (1, 4), 'cor': '38;5;33'},
            {'nome': 'Europa League', 'posicoes': (5, 5), 'cor': '38;5;180'},
            {'nome': 'Conference League', 'posicoes': (6, 6), 'cor': '38;5;64'},
        ),
        'url': 'https://www.flashscore.com/football/italy/serie-a/standings/CfujcOgK/standings/overall/',
        'aliases': (
            'serie a', 'serie a italiana', 'serie a italia', 'italianão',
            'italiano', 'liga italiana', 'campeonato italiano', 'calcio',
            'italia', 'italy',
        ),
    },
    'bundesliga': {
        'nome': 'Bundesliga',
        'feed_id': 'jg0MwVuC',
        'zonas': (
            {'nome': 'UCL', 'posicoes': (1, 4), 'cor': '38;5;33'},
            {'nome': 'Europa League', 'posicoes': (5, 5), 'cor': '38;5;180'},
            {'nome': 'Conference League', 'posicoes': (6, 6), 'cor': '38;5;64'},
        ),
        'url': 'https://www.flashscore.com/football/germany/bundesliga/standings/jg0MwVuC/live-standings/',
        'aliases': (
            'bundesliga', 'bundes', 'buli', 'liga alemã', 'liga da alemanha',
            'campeonato alemão', 'alemão', 'alemã', 'alemanha', 'germany',
        ),
    },
    'ligue-1': {
        'nome': 'Ligue 1',
        'feed_id': 'CQF28KxR',
        'zonas': (
            {'nome': 'UCL', 'posicoes': (1, 3), 'cor': '38;5;33'},
            {'nome': 'Europa League', 'posicoes': (4, 4), 'cor': '38;5;180'},
            {'nome': 'Conference League', 'posicoes': (5, 5), 'cor': '38;5;64'},
        ),
        'url': 'https://www.flashscore.com/football/france/ligue-1/standings/CQF28KxR/standings/overall/',
        'aliases': (
            'ligue 1', 'ligue1', 'l1', 'liga francesa', 'liga da frança',
            'liga da franca', 'campeonato francês', 'francesão', 'francês',
            'frances', 'frança', 'franca', 'france',
        ),
    },
}


def _normalizar(texto):
    texto = unicodedata.normalize('NFKD', str(texto or '').casefold())
    texto = ''.join(caractere for caractere in texto if not unicodedata.combining(caractere))
    return ' '.join(re.findall(r'[a-z0-9]+', texto))


_LIGA_POR_ALIAS = {
    _normalizar(alias): chave
    for chave, liga in LIGAS_CLASSIFICACAO.items()
    for alias in (chave, liga['nome'], *liga['aliases'])
}


def localizar_liga(texto):
    """Retorna a chave da liga a partir do nome ou de um apelido."""
    return _LIGA_POR_ALIAS.get(_normalizar(texto))


_FEEDS_INICIAIS_FLASHSCORE = re.compile(
    r'cjs\.initialFeeds\["([^"]+)"\]\s*=\s*\{\s*data:\s*`([^`]*)`',
    re.DOTALL,
)
_ASSINATURA_FEED_FLASHSCORE = 'SW9D1eZo'
_BASE_FEED_CLASSIFICACAO = 'https://global.flashscore.ninja/401/x/feed/to_'


def _campos_feed_flashscore(registro):
    """Separa os campos codificados de um registro do feed do Flashscore."""
    campos = {}
    for parte in registro.split('¬'):
        chave, separador, valor = parte.partition('÷')
        if separador:
            campos[chave] = valor.strip()
    return campos


def _identificar_temporada_flashscore(html):
    """Obtém o identificador da temporada nos feeds iniciais da página."""
    for feed in _FEEDS_INICIAIS_FLASHSCORE.finditer(html):
        nome_feed, dados_feed = feed.groups()
        if nome_feed not in {'summary-results', 'summary-fixtures'}:
            continue
        for registro in dados_feed.split('~'):
            temporada = _campos_feed_flashscore(registro).get('ZE')
            if temporada:
                return temporada
    raise RuntimeError('Não foi possível identificar a temporada atual no Flashscore.')


def _converter_classificacao_feed(feed):
    """Converte os registros de classificação para linhas usadas pelo HUD."""
    linhas = []
    for registro in feed.split('~'):
        campos = _campos_feed_flashscore(registro)
        posicao = campos.get('TR', '')
        time = campos.get('TN', '').strip()
        if not (posicao.isdigit() and time):
            continue

        linhas.append({
            'posicao': int(posicao),
            'time': time,
            'jogos': campos.get('TM', '0'),
            'vitorias': campos.get('TW', '0'),
            'empates': campos.get('TDR', '0'),
            'derrotas': campos.get('TL', '0'),
            'gols': campos.get('TG', '0:0'),
            'saldo': campos.get('TPF', '0'),
            'pontos': campos.get('TP', '0'),
        })

    linhas.sort(key=lambda linha: linha['posicao'])
    return linhas


_CACHE_CLASSIFICACOES = {}
_CACHE_TTL_SEGUNDOS = 90


async def obter_classificacao_liga(chave_liga):
    """Busca a classificação geral no Flashscore e reutiliza cache por 90 segundos."""
    if chave_liga not in LIGAS_CLASSIFICACAO:
        raise ValueError('Liga não reconhecida.')

    agora = time.monotonic()
    cache = _CACHE_CLASSIFICACOES.get(chave_liga)
    if cache and agora - cache['consultado'] < _CACHE_TTL_SEGUNDOS:
        return cache['linhas']

    liga = LIGAS_CLASSIFICACAO[chave_liga]
    cabecalhos = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
        'Accept-Language': 'pt-BR,pt;q=0.9,en;q=0.8',
    }
    timeout = aiohttp.ClientTimeout(total=20)
    dominio_flashscore = (
        'www.flashscore.com.br'
        if '.com.br/' in liga['url']
        else 'www.flashscore.com'
    )
    headers_feed = {
        'Accept': 'text/plain,*/*;q=0.9',
        'Accept-Language': 'pt-BR,pt;q=0.9,en;q=0.8',
        'Referer': f'https://{dominio_flashscore}/',
        'User-Agent': cabecalhos['User-Agent'],
        'x-fsign': _ASSINATURA_FEED_FLASHSCORE,
        'x-referer': dominio_flashscore,
    }
    try:
        async with aiohttp.ClientSession(timeout=timeout, headers=cabecalhos) as sessao:
            async with sessao.get(liga['url']) as resposta:
                if resposta.status != 200:
                    raise RuntimeError(f'Flashscore respondeu com HTTP {resposta.status}.')
                html = await resposta.text()

            temporada = _identificar_temporada_flashscore(html)
            url_feed = (
                f"{_BASE_FEED_CLASSIFICACAO}{temporada}_"
                f"{liga['feed_id']}_1"
            )
            async with sessao.get(url_feed, headers=headers_feed) as resposta:
                if resposta.status != 200:
                    raise RuntimeError(
                        f'Flashscore respondeu com HTTP {resposta.status} '
                        'ao consultar o feed da classificação.'
                    )
                feed = await resposta.text()
    except asyncio.TimeoutError as erro:
        raise RuntimeError('A consulta ao Flashscore demorou demais.') from erro
    except aiohttp.ClientError as erro:
        raise RuntimeError('Não foi possível acessar o Flashscore agora.') from erro

    linhas = _converter_classificacao_feed(feed)
    if not linhas:
        raise RuntimeError('O Flashscore não retornou linhas para essa classificação.')

    _CACHE_CLASSIFICACOES[chave_liga] = {
        'consultado': time.monotonic(),
        'linhas': linhas,
    }
    return linhas
