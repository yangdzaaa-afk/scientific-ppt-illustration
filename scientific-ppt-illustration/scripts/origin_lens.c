// SPDX-License-Identifier: MIT
#include <Origin.h>

int spi_lens_ellipse(string name)
{
    GraphLayer gl = Project.ActiveLayer();
    GraphObject go = gl.CreateGraphObject(GROT_ELLIPSE);
    if (!go) return -1;
    go.SetName(name);
    Tree tr;
    tr = go.GetFormat(FPB_ALL, FOB_ALL, true, true);
    tr.Root.Fill.Color.nVal = INDEX_COLOR_TRANSPARENT;
    go.UpdateThemeIDs(tr.Root);
    go.ApplyFormat(tr, true, true);
    return 1;
}

// Cover only the four corners of the detail layer on a white plotting field.
int spi_lens_corners()
{
    GraphLayer gl = Project.ActiveLayer();
    for(int i=0; i<4; i++) {
        GraphObject go = gl.CreateGraphObject(GROT_POLYGON);
        if(!go) return -1;
        go.Attach = ATTACH_TO_SCALE;
        vector vx(68), vy(68);
        double sx = i<2 ? 1 : -1;
        double sy = i%2 ? -1 : 1;
        for(int j=0; j<=64; j++) {
            double a = j*1.5707963267948966/64;
            vx[j] = 0.5 + sx*0.5*cos(a);
            vy[j] = 0.5 + sy*0.5*sin(a);
        }
        vx[65]=0.5; vy[65]=0.5+sy*0.51;
        vx[66]=0.5+sx*0.51; vy[66]=0.5+sy*0.51;
        vx[67]=0.5+sx*0.51; vy[67]=0.5;
        Tree tr;
        tr.Root.Data.X.dVals=vx;
        tr.Root.Data.Y.dVals=vy;
        tr.Root.Fill.Color.nVal=SYSCOLOR_WHITE;
        tr.Root.Border.Color.nVal=SYSCOLOR_WHITE;
        go.UpdateThemeIDs(tr.Root);
        go.ApplyFormat(tr,true,true);
        go.Attach = 0;
    }
    return 1;
}
