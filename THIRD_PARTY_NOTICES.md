# Third-party notices

This repository contains original code, documentation, and example PowerPoint files created for `scientific-ppt-illustration`. The MIT License in `LICENSE` applies only to those package-authored materials.

## Python dependencies

- `python-pptx` is used under the MIT License. See the project distribution for its license text: <https://github.com/scanny/python-pptx>.
- `lxml` is used under the BSD 3-Clause License. See: <https://github.com/lxml/lxml>.
- `Shapely` is an optional dependency used only by `planar_geometry.py`, under the BSD 3-Clause License. It is listed separately in `scientific-ppt-illustration/requirements-geometry.txt`; the core skill does not require it. See: <https://github.com/shapely/shapely>.

Install or obtain dependencies independently under their own terms. This repository does not bundle their source distributions.

## Method references

During development, user-supplied PowerPoint files were inspected to learn general native PowerPoint construction techniques. This public package intentionally excludes those source files, exports, thumbnails, logos, media, metadata, and object-level catalogs. The documentation describes general methods such as separating geometry from style, using semantic groups, building compound paths, and controlling PowerPoint native 3D properties; it is not a copy or redistribution of the reference artwork.

Any third-party deck, logo, brand name, or other supplied material remains subject to its own terms. No permission to redistribute such material is granted here. In particular, a source deck's in-file attribution or Creative Commons label does not by itself license unrelated logos, media, or the complete deck for this repository.
