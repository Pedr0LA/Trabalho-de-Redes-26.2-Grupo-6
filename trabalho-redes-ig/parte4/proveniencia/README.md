# Proveniência dos dados

As três rodadas entregues foram executadas na VM com a versão corrigida
do coletor. A VM não continha o repositório Git do grupo, por isso o campo
`commit` dos metadados é `desconhecida`. O campo `commit_base` identifica
o commit do clone que serviu de base, e `sha256_codigo` identifica o código
da execução.

Os arquivos `p4_analysis.py` e `plot_cwnd.py` nesta pasta são os originais
da VM, recuperados do ZIP da coleta. As versões atuais desses dois arquivos
estão na pasta principal de Parte 4 e incluem a plotagem com três painéis e
a análise adicional. A versão atual de `analise_fatores.py` é posterior à coleta.

Os outros seis arquivos enumerados em `sha256_codigo` permanecem na pasta
principal. Os SHA-256 de todos os oito arquivos foram conferidos com os
metadados originais das três rodadas. Os metadados preservam os valores
registrados no momento da coleta.
