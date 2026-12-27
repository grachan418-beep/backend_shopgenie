import 'package:flutter/material.dart';
import '../services/api_service.dart';

class StorefrontReviews extends StatefulWidget{
  const StorefrontReviews({super.key});
  @override
  State<StorefrontReviews> createState()=>_ReviewsState();
}
class _ReviewsState extends State<StorefrontReviews>{
  final api=ApiService();
  String sort='recent';
  int rating=0;
  late Future<List<dynamic>> result=load();
  Future<List<dynamic>> load()=>Future.wait([
    api.get('/api/shops/my_shop/reviews/',queryParams:{'sort':sort,if(rating>0)'rating':rating},forceRefresh:true),
    api.get('/api/shops/my_shop/storefront/',forceRefresh:true)]);
  void reload()=>setState(()=>result=load());
  Future<void> act(Map r,String action)async{
    final id=r['id'];
    final isReport=action=='Report';
    var text=isReport?'':r['reply']?['body']?.toString()??'';
    final value=await showDialog<bool>(context:context,builder:(ctx)=>AlertDialog(title:Text(action),
      content:action=='Remove reply'?const Text('Remove your public response?'):TextFormField(initialValue:text,onChanged:(v)=>text=v,maxLines:3,maxLength:isReport?500:1200,
        decoration:InputDecoration(labelText:isReport?'Reason':'Public response')),
      actions:[TextButton(onPressed:()=>Navigator.pop(ctx,false),child:const Text('Cancel')),FilledButton(onPressed:()=>Navigator.pop(ctx,true),child:Text(action))]));
    if(value!=true)return;
    final path='/api/shops/my_shop/reviews/$id/reply/';
    try{
      if(isReport){await api.post('/api/shops/my_shop/feedback/review/$id/report/',body:{'reason':text.trim()});}
      else if(action=='Remove reply'){await api.delete(path);}
      else{await api.put(path,body:{'body':text.trim()});}
      if(mounted)reload();
    }catch(e){if(mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text(e.toString())));}
  }
  @override
  Widget build(BuildContext context)=>Scaffold(appBar:AppBar(title:const Text('Customer reviews')),body:FutureBuilder<List<dynamic>>(future:result,builder:(context,s){
    if(s.hasError)return Center(child:TextButton(onPressed:reload,child:const Text('Could not load reviews ? Retry')));
    if(!s.hasData)return const Center(child:CircularProgressIndicator());
    final entries=s.data![0] as List;
    final shop=s.data![1];
    return ListView(padding:const EdgeInsets.all(18),children:[
      Text(shop['review_count']==0?'No reviews yet':'${shop['average_rating']} / 5 ? ${shop['review_count']} reviews',style:Theme.of(context).textTheme.headlineSmall),
      Wrap(spacing:16,children:[
        DropdownButton<int>(value:rating,items:[for(int n=0;n<=5;n++)DropdownMenuItem(value:n,child:Text(n==0?'All ratings':'$n stars'))],onChanged:(v){rating=v??0;reload();}),
        DropdownButton<String>(value:sort,items:[for(final e in {'recent':'Recent','highest':'Highest rating','lowest':'Lowest rating'}.entries)DropdownMenuItem(value:e.key,child:Text(e.value))],onChanged:(v){sort=v??'recent';reload();}),
      ]),
      for(final r in entries)Card(child:Padding(padding:const EdgeInsets.all(16),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
        Text('${r['rating']} / 5',style:Theme.of(context).textTheme.titleLarge),Text(r['comment']),
        if(r['reply']!=null)Text('Your response: ${r['reply']['body']}'),Wrap(children:[
          TextButton(onPressed:()=>act(r,'Save reply'),child:Text(r['reply']==null?'Reply':'Edit reply')),
          if(r['reply']!=null)TextButton(onPressed:()=>act(r,'Remove reply'),child:const Text('Remove reply')),
          TextButton(onPressed:()=>act(r,'Report'),child:const Text('Report')),
        ]),
      ]))),
    ]);
  }));
}
