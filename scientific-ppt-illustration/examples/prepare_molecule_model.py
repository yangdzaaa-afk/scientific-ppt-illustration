# SPDX-License-Identifier: MIT
"""Prepare an explicit molecule-model JSON from SMILES when RDKit is available.

This helper creates an approximate conformer for illustration. It is not a
replacement for experimental or quantum-chemical coordinates.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def prepare(smiles: str, output: Path, name: str = '') -> None:
    try:
        from rdkit import Chem
        from rdkit.Chem import AllChem
    except ImportError as error:
        raise RuntimeError('该可选脚本需要 RDKit；请在已配置 RDKit 的环境中运行。') from error
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None:
        raise ValueError(f'无法解析 SMILES: {smiles}')
    molecule = Chem.AddHs(molecule)
    status = AllChem.EmbedMolecule(molecule, randomSeed=0xC0FFEE, useRandomCoords=False)
    if status != 0:
        raise ValueError('RDKit 无法为该 SMILES 生成 3D 构象')
    try:
        AllChem.UFFOptimizeMolecule(molecule, maxIters=200)
    except Exception:
        # Keep the embedded conformer if UFF has no parameters for a minor atom.
        pass
    conformer = molecule.GetConformer()
    atoms = []
    for atom in molecule.GetAtoms():
        point = conformer.GetAtomPosition(atom.GetIdx())
        atoms.append({'element': atom.GetSymbol(), 'x': point.x, 'y': point.y,
                      'z': point.z, 'index': atom.GetIdx()})
    bonds = [{'a': bond.GetBeginAtomIdx(), 'b': bond.GetEndAtomIdx(),
              'order': int(round(bond.GetBondTypeAsDouble()))}
             for bond in molecule.GetBonds()]
    output.write_text(json.dumps({'name': name or smiles, 'smiles': smiles,
                                  'atoms': atoms, 'bonds': bonds},
                                 ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--smiles', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--name', default='')
    args = parser.parse_args()
    prepare(args.smiles, args.out, args.name)
