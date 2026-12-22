"""Agenda persistente no PostgreSQL, separada dos aniversários e do ERP."""
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from parceiros import conexao

TAMANHO_PAGINA = 500


def preparar(conn):
    # Serializa apenas a criação inicial, evitando corrida entre workers.
    conn.execute('SELECT pg_advisory_xact_lock(17340521)')
    conn.execute('''CREATE TABLE IF NOT EXISTS smartone_agenda (
        id UUID PRIMARY KEY, dados JSONB NOT NULL,
        inicio TIMESTAMP NOT NULL, entrega TIMESTAMP NOT NULL,
        status TEXT NOT NULL, versao INTEGER NOT NULL DEFAULT 1,
        atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW())''')
    conn.execute('CREATE INDEX IF NOT EXISTS smartone_agenda_inicio ON smartone_agenda (inicio)')
    conn.execute('CREATE INDEX IF NOT EXISTS smartone_agenda_entrega ON smartone_agenda (entrega)')


def apresentar(row):
    return dict(row['dados'], id=str(row['id']), versao=row['versao']) if row else None


def consultar(inicio, fim, agora, atrasados=False, *, busca='', status='', pagina=1):
    filtro_atrasados = "status NOT IN ('Entregue', 'Cancelado') AND entrega < %s"
    if busca:
        filtro = """strpos(lower(concat_ws(' ', dados->>'nome', dados->>'telefone',
                    dados->>'aparelho', dados->>'servico', dados->>'os',
                    dados->>'responsavel')), lower(%s)) > 0"""
        args = (busca,)
    elif atrasados:
        filtro, args = filtro_atrasados, (agora,)
    else:
        filtro = '((inicio >= %s AND inicio < %s) OR (entrega >= %s AND entrega < %s))'
        args = (inicio, fim, inicio, fim)
    if status:
        filtro += ' AND status = %s'
        args += (status,)
    ordem = 'inicio DESC, id' if busca else 'inicio, id'
    with conexao() as conn:
        preparar(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT count(*) AS total FROM smartone_agenda WHERE ' + filtro, args)
            total = cur.fetchone()['total']
            offset = min((pagina - 1) * TAMANHO_PAGINA, total)
            cur.execute('SELECT * FROM smartone_agenda WHERE ' + filtro +
                        ' ORDER BY ' + ordem + ' LIMIT %s OFFSET %s', (*args, TAMANHO_PAGINA, offset))
            rows = [apresentar(r) for r in cur.fetchall()]
            cur.execute('SELECT count(*) AS total FROM smartone_agenda WHERE ' + filtro_atrasados, (agora,))
            return rows, total, cur.fetchone()['total']


def obter(identificador):
    with conexao() as conn:
        preparar(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM smartone_agenda WHERE id = %s', (identificador,))
            return apresentar(cur.fetchone())


def salvar(identificador, dados, versao):
    with conexao() as conn:
        preparar(conn)
        valores = (Jsonb(dados), dados['inicio'], dados['entrega'], dados['status'])
        if versao == 0:
            # O UUID assinado do formulário impede duplicação por reenvio.
            conn.execute('''INSERT INTO smartone_agenda (dados, inicio, entrega, status, id)
                VALUES (%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING''', (*valores, identificador))
        else:
            result = conn.execute('''UPDATE smartone_agenda SET dados=%s, inicio=%s,
                entrega=%s, status=%s, versao=versao+1, atualizado_em=NOW()
                WHERE id=%s AND versao=%s''', (*valores, identificador, versao))
            if result.rowcount != 1:
                raise ValueError('Este serviço foi alterado em outra tela. Reabra a edição antes de salvar.')


class Revisao(Exception):
    def __init__(self, atual, proposta, campos, mensagem):
        super().__init__(mensagem)
        self.atual = atual
        self.proposta = dict(proposta, id=atual['id'], versao=atual['versao'])
        self.campos = campos
        self.mensagem = mensagem


def editar(identificador, proposta, versao, original, validar):
    with conexao() as conn:
        preparar(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute('SELECT * FROM smartone_agenda WHERE id = %s FOR UPDATE', (identificador,))
            atual = apresentar(cur.fetchone())
        if atual is None:
            raise ValueError('Este serviço já não está na agenda.')
        dados = proposta.copy()
        if versao != atual['versao']:
            conflitos = {}
            # Nome, telefone e vínculo cadastral identificam o mesmo cliente.
            grupos = [('nome', 'telefone', 'cliente_id')]
            grupos.extend((campo,) for campo in proposta if campo not in grupos[0])
            for grupo in grupos:
                if all(proposta[c] == atual.get(c, '') for c in grupo):
                    continue
                if original and all(proposta[c] == original.get(c, '') for c in grupo):
                    dados.update({c: atual.get(c, '') for c in grupo})
                elif not original or any(atual.get(c, '') != original.get(c, '') for c in grupo):
                    conflitos.update({c: atual.get(c, '') for c in grupo if c != 'cliente_id'})
            if conflitos:
                raise Revisao(atual, dados, conflitos, 'Confira os campos alterados em outra tela. Ajuste o formulário e salve para confirmar.')
            try:
                dados = validar(dados)
            except ValueError as erro:
                raise Revisao(atual, dados, {}, str(erro)) from erro
        if any(atual.get(c, '') != v for c, v in dados.items()):
            conn.execute('''UPDATE smartone_agenda SET dados=%s, inicio=%s, entrega=%s,
                status=%s, versao=versao+1, atualizado_em=NOW() WHERE id=%s''',
                (Jsonb(dados), dados['inicio'], dados['entrega'], dados['status'], identificador))
        return dados
