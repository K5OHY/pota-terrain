import duckdb,pickle,math
B=pickle.load(open('work/bounds.pkl','rb'))
rows=[(r,*b[1].buffer(.002).bounds) for r,b in B.items() if b[1] is not None and not b[1].is_empty]
c=duckdb.connect(); c.execute("create table p(ref varchar,x0 double,y0 double,x1 double,y1 double)"); c.executemany("insert into p values(?,?,?,?,?)",rows)
t=c.execute("""select p.ref,s.class,s.names.primary n,s.access_restrictions::varchar ar,s.geometry g from 'work/seg/*.parquet' s join p
 on s.bbox.xmin<=p.x1 and s.bbox.xmax>=p.x0 and s.bbox.ymin<=p.y1 and s.bbox.ymax>=p.y0 where s.class not in('motorway','trunk')""").to_arrow_table()
D={}
for a,b,n,ar,g in zip(*[t[k].to_pylist() for k in('ref','class','n','ar','g')]): D.setdefault(a,[]).append((b,n,ar,bytes(g)))
pickle.dump(D,open('work/roads.pkl','wb')); print(t.num_rows,len(D),'parks with segments;',[r[0] for r in rows if r[0] not in D])
