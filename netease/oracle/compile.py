import subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
ADAPTERS={
'Nullable': """package org.jspecify.annotations; import java.lang.annotation.*;
@Target({ElementType.TYPE_USE}) public @interface Nullable {}""",
'ChunkSnapshot':"""package dev.diorama.data;
public class ChunkSnapshot {
    public int maxY=58;
    public record Tints(int[] grass,int[] foliage,int[] dryFoliage,int[] water){}
}""",
'Long2FloatOpenHashMap':"""package it.unimi.dsi.fastutil.longs;
public class Long2FloatOpenHashMap extends java.util.HashMap<Long,Float>{}""",
'Diorama':"""package dev.diorama; public class Diorama {
 public static Diorama LOGGER=new Diorama(); public void info(Object... values){}
}"""}

def compile_java(folder):
    base=ROOT.parents[1]/'src/main/java/dev/diorama'
    sources=[base/(key+'.java') for key in ['Projection','MapStyle','bake/TileBaker','bake/TileKey','bake/TileImage','bake/Mipmaps']]
    for name,src in ADAPTERS.items():
        (folder/(name+'.java')).write_text(src)
    subprocess.run(['java','-m','jdk.compiler/com.sun.tools.javac.Main','-d',str(folder),
                    *map(str,folder.glob('*.java')),str(ROOT/'Reference.java'),*map(str,sources)],check=True)
