import { useCallback, useState } from 'react';
import { Alert, Button, Text, View } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { changes, choice, discard, keepMine, keepServer, setting, type Change } from '../lib/offline';

type Types=Record<string,{label:string;fields:Record<string,{label:string}>}>;
const shown=(value:unknown)=>value===null||value===undefined||value===''?'empty':value===true?'Yes':value===false?'No':String(value);
function describe(change:Change,types:Types) {
  const payload=JSON.parse(change.payload);
  if(change.action==='create') return {label:'New task · '+payload.title,lines:[]};
  if(change.action==='complete') return {label:'Complete task · '+(payload.expected?.title||''),lines:[]};
  const {path,body}=payload,[area,kind]=path.split('/');
  if(area!=='records') return {label:({checkins:'Habit check-in',settings:'Settings',planner:'Planner'} as Record<string,string>)[area]||'Change',lines:[]};
  const values=body.values||{},type=types[kind];
  const name=values.title||values.name||body.expected?.title||body.expected?.name||'';
  const label=(name:string)=>type?.fields[name]?.label||name;
  return {label:(body.delete?'Delete':body.expected?'Edit':'New')+' · '+(type?.label||kind)+(name?' · '+name:''),
    lines:(change.fields||[]).map(field=>label(field)+': yours is '+shown(values[field])+', the server has '+shown(change.current?.[field]))};
}
export function PendingChanges({server,onChanged}:{server:string;onChanged:()=>void}) {
  const [items,setItems]=useState<Change[]>([]);
  const [types,setTypes]=useState<Types>({});
  const load=useCallback(async()=>{
    if(!server) return;
    try {
      setTypes(JSON.parse(await setting('types')||'{}'));
      setItems(await changes(server));
    } catch {}  // The screen itself reports storage problems.
  },[server]);
  useFocusEffect(useCallback(()=>{
    void load();
    const timer=setInterval(()=>void load(),3000);
    return ()=>clearInterval(timer);
  },[load]));
  if(!items.length) return null;
  const act=(work:Promise<void>)=>void work.then(load).then(onChanged);
  const remove=(item:Change)=>Alert.alert('Discard change?','Your change will be removed from this phone.',[
    {text:'Keep',style:'cancel'},{text:'Discard',style:'destructive',onPress:()=>act(discard(item.id))}
  ]);
  return <View style={{gap:8}}>
    <Text style={{color:'#fff'}}>{items.length===1?'1 pending change':items.length+' pending changes'}</Text>
    {items.map(item=>{
      const {label,lines}=describe(item,types),option=choice(item);
      return <View key={item.id} style={{gap:6,backgroundColor:'#232641',padding:12,borderRadius:10}}>
        <Text style={{color:'#ddd'}}>{label}</Text>
        {item.error&&<Text style={{color:'#ffc9a9'}}>{item.error}</Text>}
        {lines.map(line=><Text key={line} style={{color:'#ddd'}}>{line}</Text>)}
        {option==='mine'&&<Button title="Keep mine" onPress={()=>act(keepMine(item))}/>}
        {option==='copy'&&<Button title="Save as a new record" onPress={()=>act(keepMine(item))}/>}
        {option==='mine'?<Button title="Keep the server version" onPress={()=>act(keepServer(server,item))}/>:
          <Button title="Discard pending change" onPress={()=>remove(item)}/>}
      </View>;
    })}
  </View>;
}
