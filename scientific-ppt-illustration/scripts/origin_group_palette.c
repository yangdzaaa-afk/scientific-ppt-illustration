// SPDX-License-Identifier: MIT
// Read/write the GROUP's increment vector, not the RGB of each individual plot.
#include <Origin.h>

int spi_line_group_palette(int count, string colorrefs, int apply)
{
    GraphLayer layer = Project.ActiveLayer();
    if (!layer || count < 2 || layer.DataPlots.Count() != count)
        return 0;
    GroupPlot group = layer.Groups(0);
    if (!group || group.GetCount() != count)
        return 0;

    vector<int> expected(count);
    for (int i = 0; i < count; i++) {
        string token = colorrefs.GetToken(i, ',');
        if (token.IsEmpty()) return 0;
        expected[i] = RGB2OCOLOR(atoi(token));
    }
    if (apply) {
        Tree patch;
        patch.Root.Increment.LineColor.nVals = expected;
        if (group.UpdateThemeIDs(patch.Root) != 0 || !group.ApplyFormat(patch, true, true))
            return 0;
    }
    // Origin C requires assignment after Tree construction on some hosts.
    Tree trFmt;
    trFmt = group.GetFormat(FPB_ALL, FOB_ALL, true, true);
    vector<int> observed = trFmt.Root.Increment.LineColor.nVals;
    if (observed.GetSize() != count) return 0;
    for (int j = 0; j < count; j++) {
        // Origin may normalize an RGB value to an equivalent system palette entry.
        if (okutil_convert_ocolor_to_RGB(observed[j]) != okutil_convert_ocolor_to_RGB(expected[j]))
            return 0;
    }
    return 1;
}

// Plot.color can return the same base colour for every member of an
// incrementing group. Read the saved group list independently.
int spi_peer_group_color(int groupIndex, int count, int member)
{
    GraphLayer layer = Project.ActiveLayer();
    if (!layer || groupIndex < 0 || member < 0 || member >= count)
        return -1;
    GroupPlot group = layer.Groups(groupIndex);
    if (!group || group.GetCount() != count)
        return -1;
    Tree fmt;
    fmt = group.GetFormat(FPB_ALL, FOB_ALL, true, true);
    vector<int> colors = fmt.Root.Increment.LineColor.nVals;
    if (colors.GetSize() <= member)
        return -1;
    return okutil_convert_ocolor_to_RGB(colors[member]);
}
