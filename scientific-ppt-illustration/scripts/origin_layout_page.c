// SPDX-License-Identifier: MIT
// Adapted from OriginSci origin_compat.py, Copyright (c) 2026 Jakiec.
// See ../references/origin-algorithms-license.md.
#include <Origin.h>

int spi_insert(string strLayout, string strGraph, string strObjName, double dLeft, double dTop, double dWidth, double dHeight)
{
    LayoutPage lp(strLayout);
    if (!lp.IsValid()) return -1;
    GraphPage gp(strGraph);
    if (!gp.IsValid()) return -2;
    Layout ly(strLayout);
    if (!ly.IsValid())
        ly = (Layout)lp.Layers(0);
    if (!ly.IsValid()) return -3;

    GraphObject go = ly.InsertGraph(gp, strObjName);
    if (!go.IsValid()) return -4;
    go.Left = (int)(dLeft + 0.5);
    go.Top = (int)(dTop + 0.5);
    go.Width = (int)(dWidth + 0.5);
    go.Height = (int)(dHeight + 0.5);
    return 1;
}


int spi_verify(string layoutName, string graphName, string objName, int x, int y, int w, int h)
{
    LayoutPage lp(layoutName);
    GraphPage gp(graphName);
    if (!lp.IsValid() || !gp.IsValid() || !lp.Contains(gp)) return -1;
    Layout ly(layoutName);
    if (!ly.IsValid()) ly = (Layout)lp.Layers(0);
    foreach (GraphObject go in ly.GraphObjects)
    {
        int typ = -1;
        string detail = go.GetObjectType(&typ, TRUE);
        if (typ != 18 || detail.Find("[" + graphName + "]") < 0) continue;
        if (w == -1) return go.Left;
        if (w == -2) return go.Top;
        if (w == -3) return go.Width;
        if (w == -4) return go.Height;
        if (abs(go.Left-x)>2 || abs(go.Top-y)>2 || abs(go.Width-w)>2 || abs(go.Height-h)>2) return -4;
        return 1;
    }
    return -3;
}
