"""Arithmetic rank for actual remaining fixed-family offsets."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Data,linear,rewrite
from pcc.proof.prelude import Eq,Refl,Or,Inl,Inr

def look(b:Bool)->Or[Eq[b,True],Eq[b,False]]:
    match b:
        case True:return Inl(Refl())
        case False:return Inr(Refl())

class Family(Data):pass

@dataclass(frozen=True)
class Function(Family):pass
@dataclass(frozen=True)
class Iterator(Family):
    watching:Bool
@dataclass(frozen=True)
class Generator(Family):
    inline:Bool
    length:Nat
@dataclass(frozen=True)
class Coroutine(Family):pass
@dataclass(frozen=True)
class Task(Family):pass
@dataclass(frozen=True)
class VThread(Family):pass
@dataclass(frozen=True)
class ExceptionObject(Family):pass
@dataclass(frozen=True)
class Property(Family):pass
@dataclass(frozen=True)
class Single(Family):pass
@dataclass(frozen=True)
class File(Family):pass
@dataclass(frozen=True)
class Thread(Family):pass


def total(f:Family)->Nat:
    match f:
        case Function():return 5
        case Iterator(watching):return 2 if watching else 1
        case Generator(inline,count):return 2+count if inline else 2
        case Coroutine():return 3
        case Task():return 3
        case VThread():return 7
        case ExceptionObject():return 7
        case Property():return 4
        case Single():return 1
        case File():return 3
        case Thread():return 3


def source_offset(f:Family,i:Nat)->Nat:
    match f:
        case Function():
            match i:
                case 0:return 24
                case 1:return 32
                case 2:return 64
                case 3:return 80
                case _:return 88
        case Iterator(_):return 16+i*16
        case Generator(_,_):
            match i:
                case 0:return 24
                case 1:return 48
                case _:return 72+(i-2)*8
        case Coroutine():return 32+i*8
        case Task():return 16+i*8
        case VThread():
            match i:
                case 0:return 16
                case 1:return 24
                case 2:return 72
                case 3:return 112
                case 4:return 136
                case 5:return 144
                case _:return 168
        case ExceptionObject():
            match i:
                case 4:return 64
                case 5:return 72
                case 6:return 80
                case _:return 16+i*8
        case Property():
            match i:
                case 0:return 16
                case 1:return 24
                case 2:return 32
                case _:return 40
        case Single():return 16
        case File():return 56+i*8
        case Thread():return 24+i*8


def extra(i:Nat,k:Nat,n:Nat)->Nat:
    return 0 if i<k else n


def extra_mono(i:Nat,j:Nat,k:Nat,n:Nat,less:Eq[i<j,True])->Eq[extra(i,k,n)<=extra(j,k,n),True]:
    match look(i<k),look(j<k):
        case Inl(a),Inl(b):return rewrite(a,linear())
        case Inl(a),Inr(b):return rewrite(a,linear())
        case Inr(a),Inr(b):return rewrite(a,rewrite(b,linear()))
        case Inr(a),Inl(b):return linear(a,b,less)


def ranked(f:Family,i:Nat)->Nat:
    match f:
        case Function():return 24+i*8+extra(i,2,24)+extra(i,3,8)
        case Iterator(_):return 16+i*16
        case Generator(_,_):return 24+i*8+extra(i,1,16)+extra(i,2,16)
        case Coroutine():return 32+i*8
        case Task():return 16+i*8
        case VThread():return 16+i*8+extra(i,2,40)+extra(i,3,32)+extra(i,4,16)+extra(i,6,16)
        case ExceptionObject():return 16+i*8+extra(i,4,16)
        case Property():return 16+i*8
        case Single():return 16+i*8
        case File():return 56+i*8
        case Thread():return 24+i*8


def rank_strict(f:Family,i:Nat,j:Nat,less:Eq[i<j,True])->Eq[ranked(f,i)<ranked(f,j),True]:
    match f:
        case Function():return linear(less,extra_mono(i,j,2,24,less),extra_mono(i,j,3,8,less))
        case Iterator(_):return linear(less)
        case Generator(_,_):return linear(less,extra_mono(i,j,1,16,less),extra_mono(i,j,2,16,less))
        case Coroutine():return linear(less)
        case Task():return linear(less)
        case VThread():return linear(less,extra_mono(i,j,2,40,less),extra_mono(i,j,3,32,less),
            extra_mono(i,j,4,16,less),extra_mono(i,j,6,16,less))
        case ExceptionObject():return linear(less,extra_mono(i,j,4,16,less))
        case Property():return linear(less)
        case Single():return linear(less)
        case File():return linear(less)
        case Thread():return linear(less)


def source_rank(f:Family,i:Nat,bound:Eq[i<total(f),True])->Eq[source_offset(f,i),ranked(f,i)]:
    match f:
        case Function():
            match i:
                case 0:return Refl()
                case 1:return Refl()
                case 2:return Refl()
                case 3:return Refl()
                case 4:return Refl()
                case _:return linear(bound)
        case Iterator(_):return linear()
        case Generator(_,_):
            match i:
                case 0:return Refl()
                case 1:return Refl()
                case _:return linear()
        case Coroutine():return Refl()
        case Task():return Refl()
        case VThread():
            match i:
                case 0:return Refl()
                case 1:return Refl()
                case 2:return Refl()
                case 3:return Refl()
                case 4:return Refl()
                case 5:return Refl()
                case 6:return Refl()
                case _:return linear(bound)
        case ExceptionObject():
            match i:
                case 0:return Refl()
                case 1:return Refl()
                case 2:return Refl()
                case 3:return Refl()
                case 4:return Refl()
                case 5:return Refl()
                case 6:return Refl()
                case _:return linear(bound)
        case Property():
            match i:
                case 0:return Refl()
                case 1:return Refl()
                case 2:return Refl()
                case 3:return Refl()
                case _:return linear(bound)
        case Single():return linear(bound)
        case File():return Refl()
        case Thread():return Refl()
