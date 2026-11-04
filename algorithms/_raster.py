# -*- coding: utf-8 -*-
"""Shared raster I/O helpers for the microclimate algorithms (GDAL)."""
from __future__ import annotations

import math

import numpy as np

from osgeo import gdal
from qgis.core import QgsProcessingException

gdal.UseExceptions()


def read_dsm(layer):
    """Read band 1 of a raster layer as float64 with NaN nodata.

    Returns (array, geotransform, projection_wkt, pixel_size).
    """
    if layer is None:
        raise QgsProcessingException("No DSM layer.")
    if layer.crs().isValid() and layer.crs().isGeographic():
        raise QgsProcessingException(
            f"'{layer.name()}' uses a geographic CRS ({layer.crs().authid()}). "
            "Reproject it to a projected CRS (metric pixels) first - this tool "
            "reads its pixel size as a length.")
    ds = gdal.Open(layer.source(), gdal.GA_ReadOnly)
    if ds is None:
        raise QgsProcessingException(f"GDAL could not open '{layer.source()}'.")
    band = ds.GetRasterBand(1)
    arr = band.ReadAsArray().astype(np.float64)
    nodata = band.GetNoDataValue()
    if nodata is not None:
        arr[arr == nodata] = np.nan
    gt = ds.GetGeoTransform()
    proj = ds.GetProjection()
    pixel = (abs(gt[1]) + abs(gt[5])) / 2.0
    ds = None
    return arr, gt, proj, pixel


def sample_inside(provider, point, band=1):
    """``provider.sample`` that never reads outside the raster.

    A point outside the extent is answered (nan, False) without asking GDAL,
    and a point exactly on the east or south edge - inside the closed extent,
    but at pixel column/row == width/height - is moved half a pixel inward
    onto the edge pixel. Without this the GDAL provider requested a 1 x 1
    window just past the raster and printed "Access window out of range in
    RasterIO()" for every such sample (some 700 lines per matrix run).
    """
    from qgis.core import QgsPointXY
    extent = provider.extent()
    x, y = float(point.x()), float(point.y())
    if not (math.isfinite(x) and math.isfinite(y)):
        return math.nan, False
    if not (extent.xMinimum() <= x <= extent.xMaximum()
            and extent.yMinimum() <= y <= extent.yMaximum()):
        return math.nan, False
    width, height = provider.xSize(), provider.ySize()
    if width > 0 and height > 0:
        px = extent.width() / width
        py = extent.height() / height
        if x >= extent.xMaximum() - 1e-6 * px:
            x = extent.xMaximum() - 0.5 * px
        if y <= extent.yMinimum() + 1e-6 * py:
            y = extent.yMinimum() + 0.5 * py
    value, ok = provider.sample(QgsPointXY(x, y), band)
    return value, ok


def write_raster(path, arr, gt, proj, nodata, dtype=gdal.GDT_Float32):
    drv = gdal.GetDriverByName("GTiff")
    out = drv.Create(path, arr.shape[1], arr.shape[0], 1, dtype,
                     options=["COMPRESS=LZW"])
    out.SetGeoTransform(gt)
    if proj:
        out.SetProjection(proj)
    band = out.GetRasterBand(1)
    band.SetNoDataValue(nodata)
    band.WriteArray(arr)
    band.FlushCache()
    out = None
    return path


def write_raster_multiband(path, arrays, gt, proj, nodata, band_names=None,
                           dtype=gdal.GDT_Float32):
    """Write a list of equally shaped 2D arrays as the bands of one GeoTIFF."""
    if not arrays:
        raise QgsProcessingException("No bands to write.")
    h, w = arrays[0].shape
    drv = gdal.GetDriverByName("GTiff")
    out = drv.Create(path, w, h, len(arrays), dtype, options=["COMPRESS=LZW"])
    out.SetGeoTransform(gt)
    if proj:
        out.SetProjection(proj)
    for i, arr in enumerate(arrays):
        band = out.GetRasterBand(i + 1)
        band.SetNoDataValue(nodata)
        if band_names is not None and i < len(band_names):
            band.SetDescription(str(band_names[i]))
        band.WriteArray(arr)
        band.FlushCache()
    out = None
    return path


def raster_center_lonlat(layer):
    """Raster extent center as WGS84 (lon, lat)."""
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsProject
    center = layer.extent().center()
    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    xform = QgsCoordinateTransform(layer.crs(), wgs84, QgsProject.instance())
    pt = xform.transform(center)
    return pt.x(), pt.y()
