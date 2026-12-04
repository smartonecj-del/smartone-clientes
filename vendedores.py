from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row
from flask import abort, redirect, render_template, request, url_for

from parceiros import conexao, reais, valor


MODALIDADES = {
    "1": ("Tela · 1 ano de garantia", Decimal("0.015")),
    "2": ("Tela · 2 anos de garantia", Decimal("0.020")),
    "novo": ("Celular novo", Decimal("0.020")),
    "usado": ("Celular usado", Decimal("0.020")),
}


def registrar_vendedores(app, token, validar):
    @app.route("/vendedores", methods=["GET", "POST"])
    def vendedores():
        hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
        form = request.form
        contexto = dict(hoje=hoje, token=token(), reais=reais, modalidades=MODALIDADES)
        if request.method == "POST" and not validar(form.get("csrf_token")):
            abort(403)
        try:
            mes = date.fromisoformat(request.args.get("mes", hoje.strftime("%Y-%m")) + "-01")
            if not 1900 <= mes.year <= 9998:
                raise ValueError
            fim = (mes.replace(day=28) + timedelta(days=4)).replace(day=1)
        except ValueError:
            abort(400, "Mês inválido.")
        try:
            with conexao() as conn, conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT pg_advisory_xact_lock(17340523)")
                cur.execute("""CREATE TABLE IF NOT EXISTS smartone_telas_vendedores (
                    unidade TEXT NOT NULL, referencia TEXT NOT NULL, vendedor TEXT NOT NULL,
                    dia DATE NOT NULL, anos SMALLINT NOT NULL CHECK (anos IN (1,2)),
                    preco NUMERIC(12,2) NOT NULL CHECK (preco > 0),
                    comissao NUMERIC(12,2) NOT NULL, PRIMARY KEY (unidade, referencia))""")
                cur.execute("ALTER TABLE smartone_telas_vendedores ADD COLUMN IF NOT EXISTS tela VARCHAR(120)")
                cur.execute("""ALTER TABLE smartone_telas_vendedores
                    ADD COLUMN IF NOT EXISTS modalidade TEXT,
                    ADD COLUMN IF NOT EXISTS confirmada_em TIMESTAMPTZ,
                    ALTER COLUMN comissao DROP NOT NULL,
                    ALTER COLUMN anos DROP NOT NULL""")
                if request.method == "POST" and form.get("acao") == "confirmar":
                    selecionadas = form.getlist("venda")
                    if not selecionadas:
                        abort(400, "Selecione pelo menos uma venda.")
                    for item in selecionadas:
                        unidade, separador, ref = item.partition("|")
                        if not separador or unidade not in ("Matriz", "Filial") or not ref:
                            abort(400)
                        cur.execute("""UPDATE smartone_telas_vendedores SET confirmada_em = NOW(),
                            comissao = ROUND(preco * CASE COALESCE(modalidade, anos::text)
                                WHEN '1' THEN 0.015 ELSE 0.020 END, 2)
                            WHERE unidade=%s AND referencia=%s AND dia >= %s AND dia < %s
                              AND confirmada_em IS NULL""", (unidade, ref, mes, fim))
                    return redirect(url_for("vendedores", mes=mes.strftime("%Y-%m"), confirmado=1), 303)
                if request.method == "POST":
                    vendedor = " ".join(form.get("vendedor", "").split())
                    ref = form.get("referencia", "").strip().upper()
                    tela = form.get("tela", "").strip()
                    unidade = form.get("unidade")
                    modalidade = form.get("modalidade", form.get("anos"))
                    preco = valor(form.get("preco"))
                    dia = date.fromisoformat(form.get("dia", ""))
                    if (not 1 <= len(vendedor) <= 100 or not 1 <= len(ref) <= 64
                            or not 1 <= len(tela) <= 120 or unidade not in ("Matriz", "Filial") or modalidade not in MODALIDADES
                            or preco <= 0 or dia.year < 1900 or dia > hoje):
                        raise ValueError
                    anos = int(modalidade) if modalidade in ("1", "2") else None
                    cur.execute("""INSERT INTO smartone_telas_vendedores
                        (unidade,referencia,vendedor,dia,anos,preco,comissao,tela,modalidade)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (unidade, ref, vendedor, dia, anos, preco, None, tela, modalidade))
                    return redirect(url_for("vendedores", mes=dia.strftime("%Y-%m"), salvo=1), 303)
                cur.execute("""SELECT *, COALESCE(modalidade, anos::text) AS tipo FROM smartone_telas_vendedores WHERE dia >= %s AND dia < %s
                    ORDER BY dia DESC, unidade, referencia""", (mes, fim))
                vendas = cur.fetchall()
        except psycopg.errors.UniqueViolation:
            erro, status = "Esta referência já foi cadastrada nesta unidade.", 409
        except ValueError:
            erro, status = "Confira o vendedor, a OS, a data, o modelo, o valor e o tipo de venda.", 400
        except (psycopg.Error, RuntimeError):
            erro, status = "Banco de vendas indisponível. Tente novamente.", 503
        else:
            return render_template("vendedores.html", vendas=vendas, mes=mes.strftime("%Y-%m"), **contexto)
        return render_template("vendedores.html", erro=erro, mes=mes.strftime("%Y-%m"), **contexto), status
