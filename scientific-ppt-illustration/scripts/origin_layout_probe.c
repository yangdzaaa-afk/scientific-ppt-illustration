// FigurePage identity only. The separate, existing spi_verify reads coordinates.
#include <Origin.h>

int spi_layout_probe(string strObj, string strGraph)
{
    string strLayout = "FigurePage";
    LayoutPage lp(strLayout);
    if (!lp.IsValid()) return -1;
    Layout ly(strLayout);
    if (!ly.IsValid()) ly = (Layout)lp.Layers(0);
    if (!ly.IsValid()) return -2;

    int nLinks = 0;
    string strKey = "[" + strGraph + "]";
    string strFound;
    foreach (GraphObject go in ly.GraphObjects)
    {
        int nKind = -1;
        string strInfo = go.GetObjectType(&nKind, TRUE);
        if (nKind == 18 && strInfo.Find(strKey) >= 0)
        {
            nLinks++;
            strFound = go.GetName();
        }
    }
    if (nLinks != 1) return -3;
    if (!LT_set_str("spiLayoutObject", strFound)) return -6;
    if (!strObj.IsEmpty() && strFound.CompareNoCase(strObj) != 0) return -4;
    return 1;
}

// Recheck the binding immediately before changing this disposable object.
int spi_layout_edit(string strObj, string strGraph, int nRemove, int nX, int nWidth)
{
    if (strObj.IsEmpty()) return -4;
    int nCheck = spi_layout_probe(strObj, strGraph);
    if (nCheck != 1) return nCheck;
    string strLayout = "FigurePage";
    LayoutPage lp(strLayout);
    Layout ly(strLayout);
    if (!ly.IsValid()) ly = (Layout)lp.Layers(0);
    if (!ly.IsValid()) return -2;
    foreach (GraphObject go in ly.GraphObjects)
    {
        string strName = go.GetName();
        if (strName.CompareNoCase(strObj) != 0) continue;
        int nKind = -1;
        string strInfo = go.GetObjectType(&nKind, TRUE);
        if (nKind != 18 || strInfo.Find("[" + strGraph + "]") < 0) continue;
        if (nRemove == 1)
        {
            if (!go.Destroy(0)) return -10;
            return 1;
        }
        if (nRemove != 0 || nX < 0 || nWidth <= 0) return -11;
        go.Width = nWidth;
        go.Left = nX;
        return 1;
    }
    return -4;
}

// A name multiset, not a selection by collection order. Keep only object names.
int spi_layout_names()
{
    string strLayout = "FigurePage";
    LayoutPage lp(strLayout);
    if (!lp.IsValid()) return -1;
    Layout ly(strLayout);
    if (!ly.IsValid()) ly = (Layout)lp.Layers(0);
    if (!ly.IsValid()) return -2;
    string strNames = "|";
    foreach (GraphObject go in ly.GraphObjects)
    {
        string strName = go.GetName();
        if (strName.Find("|") >= 0) return -7;
        strNames += strName;
        strNames += "|";
    }
    if (!LT_set_str("spiLayoutNames", strNames)) return -6;
    return 1;
}
