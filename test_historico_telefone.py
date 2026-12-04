import ast,re,json,unicodedata
from hashlib import sha256
from decimal import Decimal,InvalidOperation,ROUND_HALF_UP
from datetime import date,datetime
from zoneinfo import ZoneInfo
from collections import defaultdict
s=open('app.py').read(); tree=ast.parse(s)
ns=dict(globals(), DIAS_EM_RISCO=90,DIAS_INATIVO=180,VIP_VALOR_MINIMO=1000,VIP_COMPRAS_MINIMAS=5)
funcs=[n for n in tree.body if isinstance(n,ast.FunctionDef) and not n.decorator_list]
exec(compile(ast.Module(body=funcs,type_ignores=[]),'app.py','exec'),ns)
def run(clientes,vendas):
 ns['listar_todos']=lambda endpoint:clientes
 ns['listar_vendas']=lambda:vendas
 return ns['gerar_base_clientes']()
def venda(i,nome='',cid='0',data='2025-09-01',valor='100'):
 return dict(id=str(i),nome_cliente=nome,cliente_id=cid,data=data,valor_total=valor)
clientes=[dict(id='1',nome='Maria Silva',celular='(38) 99999-9999'),dict(id='2',nome='Maria Souza',telefone='+55 38 99999-9999')]
vendas=[venda(1,'Maria - 38999999999'),venda(2,'Maria Souza - +55 (38) 99999-9999'),venda(3,cid='2'),venda(4,cid='1'),venda(5,'Maria Silva-38999999999'),venda(5,'Maria Silva-38999999999'),venda(6,'Maria - 38999999999',data='2025-08-31')]
r=run(clientes,vendas)
assert len(r)==1 and r[0]['compras']==5 and r[0]['total_gasto']==500,r
assert set(r[0]['ids_agrupados']) >= {'1','2'}
r=run([],vendas[:2]);assert len(r)==1 and r[0]['compras']==2
r=run([], [venda(1,'Maria - 38999999999'),venda(2,'Maria - 38988888888')]);assert len(r)==1 and r[0]["compras"]==2
r=run([], [venda(1,'Maria')]);assert len(r)==1 and r[0]['compras']==1
for vs in ([venda(1,'JOSÉ Silva'), venda(2,'José Silva - 38999999999')],
           [venda(2,'José Silva - 38999999999'), venda(1,'JOSÉ Silva')]):
 r=run([],vs);assert len(r)==1 and r[0]['compras']==2 and r[0]['total_gasto']==200
r=run([], [venda(1,'Maria'),venda(2,'Maria - 38999999999'),venda(3,'Maria - 38988888888')])
assert len(r)==1 and r[0]['compras']==3
r=run([dict(id='1',nome='José Silva'),dict(id='2',nome='Jose Silva',telefone='38999999999')],
      [venda(1,cid='1'),venda(2,cid='2'),venda(3,'José Silva')])
assert len(r)==1 and r[0]['compras']==3 and set(r[0]['ids_agrupados']) >= {'1','2'}
assert not run([], [venda(1,'Consumidor final'), venda(2,'Ana - 123')])
r=run(clientes,[venda(1,'Maria - 38999999999')]); c=r[0]
oldid=next(x for x in c['ids_agrupados'] if x.startswith('consumidor-'))
assert ns['clientes_com_aniversarios'](r,{oldid:'1990-01-01'})[0]['data_nascimento']=='1990-01-01'
print('OK: nomes diferentes, cadastros duplicados, +55, venda repetida, corte 01/09/2025, contatos distintos, sem contato e aniversários antigos')

cad = [dict(id='10', nome='Farley Silva', celular='38999999999'),
       dict(id='20', nome='FARLEY  SILVA', telefone='38988888888'),
       dict(id='30', nome='Farley da Silva')]
vs = [venda(1,cid='10'), venda(2,cid='20'), venda(3,'Farley Silva'),
      venda(4,'Fárley Silva - 38977777777'), venda(4,'Fárley Silva - 38977777777')]
for ordem in (vs, list(reversed(vs))):
 perfis = {c['id']: c for c in run(cad,ordem)}
 assert len(perfis)==2 and perfis['10']['compras']==4 and perfis['10']['total_gasto']==400
 assert '20' in perfis['10']['ids_agrupados'] and perfis['30']['compras']==0

# Mesmo nome em duas unidades: cada venda sem contato segue sua loja.
def local(i, nome, loja):
 return dict(venda(i, nome), loja_id=loja, nome_loja={'1':'Matriz','2':'Filial'}[loja])
linhas=[local(1,'Farley Silva','1'),local(2,'Farley Silva','2'),
        local(3,'Farley Silva - 38999999999','1'),local(4,'Farley Silva - 38988888888','2')]
for ordem in (linhas,linhas[::-1]):
 perfis=run([],ordem)
 assert len(perfis)==2 and all(c['compras']==2 and c['total_gasto']==200 for c in perfis)
 assert {tuple(c['lojas']) for c in perfis}=={('Matriz',),('Filial',)}
assert len(run([],linhas[:2]))==2
mesmo=[linhas[0],linhas[1],linhas[2],local(5,'Farley Silva - 38999999999','2')]
perfis=run([],mesmo)
assert len(perfis)==1 and perfis[0]['compras']==4
