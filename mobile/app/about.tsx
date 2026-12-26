import { ScrollView, Text } from 'react-native';
export default function About() {
  return <ScrollView contentContainerStyle={{padding:24}}>
    <Text style={{color:'#fff',fontSize:22}}>MyLife OS 0.3 preview</Text>
    <Text style={{color:'#ddd',marginTop:12}}>This preview caches tasks, queues task creation and completion, and notifies you about Planner reminders. Synchronization runs when you reconnect in the app. Conflicting changes can be discarded. Device delivery depends on permissions and operating system settings. Reports and routine templates are available on the website only.</Text>
  </ScrollView>;
}
