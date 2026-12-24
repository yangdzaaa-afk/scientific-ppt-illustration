// SPDX-License-Identifier: MIT
#include <Origin.h>
int spi_spectrum_fill(int index, string path, int apply)
{
    GraphLayer gl = Project.ActiveLayer();
    DataPlot dp = gl.DataPlots(index);
    Tree tr;
    if (apply) {
        if (!tr.Load(path)) return -1;
        return dp.ApplyFormat(tr, true, true);
    }
    tr = dp.GetFormat(FPB_ALL, FOB_ALL, true, true);
    return tr.Save(path);
}
