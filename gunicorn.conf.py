# Mantém a verificação de saúde disponível durante consultas ao ERP.
workers = 1
worker_class = "gthread"
threads = 4
timeout = 120


def post_worker_init(worker):
    from threading import Thread
    from app import cache_clientes
    from base_cache import BaseCarregando

    try:
        cache_clientes.obter()
    except BaseCarregando:
        pass
    Thread(target=preparar_parceiros, args=(worker,), daemon=True).start()


def preparar_parceiros(worker):
    from parceiros import conexao, preparar
    import psycopg

    try:
        with conexao() as conn:
            preparar(conn)
        worker.log.info("Cadastro de parceiros disponível no PostgreSQL.")
    except (RuntimeError, psycopg.Error):
        # A próxima consulta repete a inicialização se o banco voltar.
        worker.log.warning("Cadastro de parceiros aguardando conexão com PostgreSQL.")
