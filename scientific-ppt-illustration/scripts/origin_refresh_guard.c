// Read-only Origin C bridge. Only a positive result authorizes the caller.
#include <Origin.h>

int spi_refresh_source(int x, int y, int rows)
{
    Worksheet sheet = Project.ActiveLayer();
    if (!sheet || x < 0 || y < 0 || x == y) return 0;
    Column cx = sheet.Columns(x);
    Column cy = sheet.Columns(y);
    if (!cx || !cy || !LT_set_str("spiRefreshX", cx.GetDatasetName())
            || !LT_set_str("spiRefreshY", cy.GetDatasetName())) return 0;

    if (cy.IsMirror()) return -2;
    if (cy.IsWriteProtected() || sheet.GetLock(OAM_DATA_RANGE)) return -3;
    vector<uint> incoming, outgoing;
    int n = cy.FindIncomingOperations(incoming);
    int m = cy.FindOutgoingOperations(outgoing);
    if (n < 0 || m < 0) return 0;
    if (n) return -4;
    if (m) return -5;
    // Cell formulas and live links are distinct from column Fx. Keep the
    // per-row read in the server and return the first suspect one-based row.
    if (rows < 1) return 0;
    double kind;
    string query, reference;
    char raw[4096];
    for (int r = 1; r <= rows; r++) {
        query.Format("cell(%d,%d,1)", r, y+1);
        if (!sheet.LT_evaluate(query, &kind) || kind != 0) return 1+r;
        // range:// and web references can have numeric kind zero. Inspect
        // the raw reference too; never treat an unreadable string as clear.
        query += "$";
        if (!sheet.LT_get_str(query, raw, 4096)) return 1+r;
        reference = raw;
        if (reference.Find("://") >= 0 || reference.Find("=") >= 0) return 1+r;
    }
    return 1;
}

// Other graph types need only prove disjoint ownership, not ordinary XY semantics.
int spi_refresh_other(int i, string target)
{
    GraphLayer layer = Project.ActiveLayer();
    if (!layer || i < 0 || target.IsEmpty()) return 0;
    DataPlot p = layer.DataPlots(i);
    DataRange data;
    vector<string> names;
    if (!p || !p.GetDataRange(data) || data.GetNamesOfDatasets(names) <= 0) return 0;
    for (int j = 0; j < names.GetSize(); j++) {
        if (names[j] == target) return -1;
    }
    return 1;
}

int spi_refresh_plot(int i)
{
    GraphLayer layer = Project.ActiveLayer();
    if (!layer || i < 0) return 0;
    DataPlot p = layer.DataPlots(i);
    XYRange xy;
    Column x, y, err, extra;
    string xn, yn, en, rows;
    int a, b, c, d, e, f;
    if (!p || !p.GetDataRange(xy) || !xy.GetXColumn(x, 0, &a, &b)
            || !xy.GetYColumn(y, 0, &c, &d) || xy.GetYColumn(extra, 1)
            || !xy.GetDatasetNames(yn, xn, en) || xn.IsEmpty() || yn.IsEmpty()
            || a != c || b != d) return 0;
    if (xy.GetErrColumn(err, 0, &e, &f)) {
        if (en.IsEmpty() || a != e || b != f || xy.GetErrColumn(extra, 1)) return 0;
    } else if (!en.IsEmpty()) return 0;
    rows.Format("%d:%d", a, b);
    return LT_set_str("spiRefreshX", xn) && LT_set_str("spiRefreshY", yn)
        && LT_set_str("spiRefreshErr", en) && LT_set_str("spiRefreshRows", rows);
}
