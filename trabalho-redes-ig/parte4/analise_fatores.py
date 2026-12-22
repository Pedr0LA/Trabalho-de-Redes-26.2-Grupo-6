"""Comparações adicionais dos itens 4.3 e 4.4, sem alterar os dados originais.

Uso: python3 analise_fatores.py [diretorio com eventos.csv e ciclos_todos.csv]
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import t


def classificar(eventos):
    validos = ((eventos.n_fluxos == 2) & ~eventos.timeout_possivel
               & eventos.U_antes.notna() & eventos.U_pos_recuperacao.notna())
    dados = eventos.loc[validos].copy()
    x, y = dados.flow1_cwnd_antes, dados.flow2_cwnd_antes
    u, v = dados.flow1_cwnd_pos, dados.flow2_cwnd_pos
    # Multiplicação cruzada evita erro de ponto flutuante na fronteira de meio pacote.
    diferenca = abs(u*y - v*x)
    comum = (u < x) & (v < y) & (2*diferenca <= x+y)
    dados['grupo'] = np.select(
        [comum & (diferenca == 0), comum],
        ['Iguais', 'Só com arredondamento'], default='Demais casos')
    dados['metade'] = (abs(2*u-x) <= 1) & (abs(2*v-y) <= 1)
    dados['exata'] = (2*u == x) & (2*v == y)
    return dados


def resumir(nome, ciclos, por_rep, totais):
    print(f'\n{nome} ({len(ciclos)} ciclos)')
    resumo = ciclos.groupby('rep').razao_observada.agg(['count', 'mean'])
    print(resumo.to_string(float_format=lambda v: f'{v:.6f}'))
    for rep, linha in resumo.iterrows():
        por_rep.append(dict(criterio=nome, rep=rep, ciclos=int(linha['count']),
                            media=linha['mean']))
    medias = resumo['mean']
    media = medias.mean()
    resultado = dict(criterio=nome, ciclos=len(ciclos), reps_com_ciclos=len(medias),
                     media_reps=media, media_ciclos=ciclos.razao_observada.mean(),
                     ic95_inf=np.nan, ic95_sup=np.nan)
    if len(medias) < 3:
        print('Menos de três repetições com ciclos. IC não calculado.')
        totais.append(resultado)
        return
    margem = t.ppf(0.975, len(medias)-1) * medias.std() / np.sqrt(len(medias))
    resultado.update(ic95_inf=media-margem, ic95_sup=media+margem)
    totais.append(resultado)
    print(f'Média das repetições = {media:.6f}, IC 95% = [{media-margem:.6f}, {media+margem:.6f}]')


def analisar(eventos, ciclos, pasta):
    dados = classificar(eventos)
    dados['beta1'] = dados.flow1_cwnd_pos / dados.flow1_cwnd_antes
    dados['beta2'] = dados.flow2_cwnd_pos / dados.flow2_cwnd_antes
    dados.to_csv(pasta / 'fatores_eventos.csv', index=False)
    comparacoes = []
    print('4.3 — comparação com a tolerância da análise inicial')
    for grupo, parte in dados.groupby('grupo'):
        print(f'{grupo} ({len(parte)} eventos)')
        for coluna in ['U_imediato', 'U_pos_recuperacao']:
            medidos = parte.dropna(subset=[coluna])
            manteve = abs(medidos[coluna] - medidos.U_antes) <= medidos.tolerancia
            comparacoes.append(dict(grupo=grupo, momento=coluna, eventos=len(medidos),
                                     manteve=int(manteve.sum()), variou=int((~manteve).sum())))
            print(f'  {coluna}: {manteve.sum()} de {len(medidos)} mantiveram U')
    pd.DataFrame(comparacoes, columns=['grupo', 'momento', 'eventos', 'manteve', 'variou']).to_csv(
        pasta / 'fatores_preservacao.csv', index=False)

    # Preserva cada par original. Não formamos novos pares entre eventos filtrados.
    inicio = dados.rename(columns={'evento': 'evento_inicial'})
    fim = eventos[['rep', 'evento', 'flow1_cwnd_antes', 'flow2_cwnd_antes']].rename(
        columns={'evento': 'evento_final', 'flow1_cwnd_antes': 'fim1', 'flow2_cwnd_antes': 'fim2'})
    aceitos = ciclos[ciclos.motivo == 'aceito']
    pares = aceitos.merge(inicio, on=['rep', 'evento_inicial'], validate='1:1')
    pares = pares.merge(fim, on=['rep', 'evento_final'], validate='1:1')
    pares['mesmo_aumento'] = (pares.fim1 - pares.flow1_cwnd_pos) == (pares.fim2 - pares.flow2_cwnd_pos)
    pares[['rep', 'evento_inicial', 'evento_final', 'beta1', 'beta2', 'metade', 'exata',
           'mesmo_aumento', 'razao_observada']].to_csv(pasta / 'fatores_ciclos.csv', index=False)
    print(f'\n4.4 — {len(pares)} de {len(aceitos)} ciclos com medições para a comparação')
    por_rep, totais = [], []
    resumir('Análise inicial', aceitos, por_rep, totais)
    for nome, criterio in [('Metade com arredondamento', pares.metade), ('Metade exata', pares.exata)]:
        resumir(nome, pares[criterio], por_rep, totais)
        resumir(nome + ' e mesmo aumento', pares[criterio & pares.mesmo_aumento], por_rep, totais)
    pd.DataFrame(por_rep, columns=['criterio', 'rep', 'ciclos', 'media']).to_csv(
        pasta / 'fatores_ciclos_resumo.csv', index=False)
    pd.DataFrame(totais).to_csv(pasta / 'fatores_ic95.csv', index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pasta', nargs='?', type=Path,
                        default=Path(__file__).parent / 'resultados/p4')
    pasta = parser.parse_args().pasta
    analisar(pd.read_csv(pasta / 'eventos.csv'), pd.read_csv(pasta / 'ciclos_todos.csv'), pasta)


if __name__ == '__main__':
    main()
