# SPDX-License-Identifier: MIT
"""Paired Pearson features retain small representable variations on a large baseline."""
from fractions import Fraction
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from origin_analysis import derive


def matrix(a, method="pearson"):
    fields = ["Counter", "Monitor", "Control"]
    panels, info=derive(dict(id="Pairs",mode="correlation",features=fields,method=method),fields,a)
    p=panels[0]
    assert info["features"]==fields and p[3]["cells"]=={"columns":fields,"rows":fields}
    return p[2]


def coefficient(x,y):
    # Dot products of exact differences, separately from production NumPy.
    x=[Fraction(float(v)) for v in x]; y=[Fraction(float(v)) for v in y]
    mx=sum(x)/len(x);my=sum(y)/len(y)
    dx=[v-mx for v in x];dy=[v-my for v in y]
    cross=sum(a*b for a,b in zip(dx,dy));ss=sum(a*a for a in dx)*sum(b*b for b in dy)
    return (1 if cross>=0 else -1)*math.sqrt(float(cross**2/ss))


@pytest.mark.parametrize("s",["laser","delay","extreme","ordinary","tiny"])
def test_all_paired_cells_against_exact_centered_products(s):
    if s=="laser":
        p=np.tile([0.,1.,0.,1.],3);q=np.tile([0.,0.,1.,1.],3)
        a=np.column_stack((2.**48+p/16,2.**48+(1-p)/16,.750+q/8))
    elif s=="delay":
        p=np.array([1]+[0]*19);q=np.arange(20)%2
        a=np.column_stack((950000000000000+p,650000000000000+(1-p),.625+q/8))
    else:
        size={"extreme":2.**1023,"ordinary":1.,"tiny":2.**-1022}[s]
        a=np.array([[size,-size,2.],[-size,size,1.],[0.,size,3.],[size,0.,1.]])
    src=a.copy();want=[[coefficient(x,y) for x in a.T] for y in a.T]
    with np.errstate(over="raise",invalid="raise"):
        np.testing.assert_allclose(matrix(a),want,rtol=2e-14,atol=2e-14)
        np.testing.assert_allclose(matrix(a[::-1]),want,rtol=2e-14,atol=2e-14)
    assert np.array_equal(a,src)


def test_rank_and_constant_contract_not_redefined():
    o=2.**52
    a=np.array([[o,o+1,0],[o+1,o,2],[o,o+1,1],[o+1,o,3]])
    near=a-a[0]
    np.testing.assert_array_equal(matrix(a,"spearman"),matrix(near,"spearman"))
    a[:,1]=o
    with pytest.raises(ValueError,match="Constant feature"):matrix(a)
