// SPDX-License-Identifier: MIT
// Isolated read-only probe for saved-project edits. Source-backed XY, not an axis title.
#include <Origin.h>

int spi_saved_lens_plot(int index, int check, double lo, double hi)
{
    GraphLayer layer = Project.ActiveLayer();
    if (!layer || index < 0) return 0;
    DataPlot plot = layer.DataPlots(index);
    XYRange xy;
    Column cx, cy, ce, secondY;
    int x1, x2, y1, y2;
    string xn, yn;
    if (!plot || !plot.GetDataRange(xy) || !xy.GetXColumn(cx, 0, &x1, &x2)
        || !xy.GetYColumn(cy, 0, &y1, &y2) || !xy.GetDatasetNames(yn, xn)
        || xn.IsEmpty() || yn.IsEmpty() || xy.GetErrColumn(ce)
        || xy.GetYColumn(secondY, 1)) return 0;
    if (!check) {
        string rows;
        rows.Format("%d:%d:%d:%d", x1, x2, y1, y2);
        return LT_set_str("spiLensPlotX", xn) && LT_set_str("spiLensPlotY", yn)
            && LT_set_str("spiLensPlotRows", rows) && LT_set_str("spiLensPlotUnit", cx.GetUnits())
            && LT_set_str("spiLensPlotLabel", cx.GetLongName());
    }
    vector vx, vy;
    if (!(lo < hi) || !xy.GetData(vy, vx) || vx.GetSize() < 2 || vx.GetSize()!=vy.GetSize()) return 0;
    bool ascending = vx[1] > vx[0];
    int inside = 0, last = vx.GetSize()-1;
    for (int i=0; i<=last; i++) {
        if (is_missing_value(vx[i]) || is_missing_value(vy[i])
            || !(vx[i]-vx[i]==0 && vy[i]-vy[i]==0)) return 0; // also reject IEEE infinities
        if (i>0 && (ascending ? vx[i]<=vx[i-1] : vx[i]>=vx[i-1])) return 0;
        if (lo<=vx[i] && vx[i]<=hi) inside++;
    }
    return inside>=2 && (ascending ? vx[0]<=lo && hi<=vx[last] : vx[last]<=lo && hi<=vx[0]);
}
